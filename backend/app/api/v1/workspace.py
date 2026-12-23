"""
Role-Based Workspace Domain Endpoints (Admin, Yard, Operator, Insurer).
Backed by Supabase (`platform.*`, `industrial.*`) and DatasetProfileService,
with authentic UCI MetroPT-3 telemetry extracts & seamless offline fallback.
"""

import copy
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
import logging
import re
import threading
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from .replay import get_pipeline_service, get_replay_service
from ...adapters.dynamic_csv_adapter import DynamicCSVAdapter, preview_csv_bytes
from ...adapters.metropt_adapter import METROPT_EPISODES, MetroPTAdapter
from ...core.config import get_settings
from ...models.replay import ExpiryStatusResponse, PostRepairSignoffRequest, PostRepairSignoffResponse
from ...services.auth_service import AuthUser, get_current_user, require_roles
from ...services.dataset_profile_service import ChannelSpec, DatasetProfile, WindowConfig, get_dataset_profile_service
from ...services.industrial_pipeline import IndustrialPipelineService
from ...services.operating_context import classify_operating_context
from ...services.replay_service import ReplayService
from ...services.supabase_store import get_supabase_workspace_client
from ...services.ttl_sweeper import compute_asset_expiry_status, sweep_expired_decisions_once

logger = logging.getLogger("lotew.industrial.api.workspace")
router = APIRouter(
    prefix="/api/v1/industrial",
    tags=["Workspace Management & Records"],
    dependencies=[Depends(get_current_user)],
)


class TenantCreate(BaseModel):
    name: str
    industry: str = "Rail Pneumatic Fleet"
    access: str = "Active"
    manager_name: Optional[str] = None
    manager_email: Optional[str] = None


class AssetCreate(BaseModel):
    asset_id: Optional[str] = None
    asset_name: Optional[str] = None
    tenant_name: str
    asset_type: str = "Rotary Screw Air Compressor (APU)"
    profile_id: Optional[str] = None
    components: List[str]


class AssetComponentsAppend(BaseModel):
    components: List[str]


class BaselineCreate(BaseModel):
    cycle: int = 1
    note: str = "Recorded compressor handover measurements; Stage-2 sign-off tracks independent verification."
    channels: Optional[List[Dict[str, Any]]] = None


class UserCreate(BaseModel):
    name: str
    email: str
    role: str
    scope: str


class UserUpdate(BaseModel):
    role: Optional[str] = None
    scope: Optional[str] = None
    status: Optional[str] = None


class AssetAssignmentsUpdate(BaseModel):
    operator_emails: List[str] = []


class ClaimCreate(BaseModel):
    asset_id: str
    rental_party: str = "Metro do Porto — Line 3 Fleet"
    component_name: str
    amount_demo_usd: float
    incident_start_time: Optional[str] = None
    incident_end_time: Optional[str] = None
    lead_in_hours: int = 24
    assigned_insurer_id: Optional[str] = "INS-METRO-01"
    assigned_insurer_name: Optional[str] = None
    assigned_reviewer_email: Optional[str] = None
    baseline_id: Optional[str] = "BL-APU01-v1"
    replay_scope: str = "CLAIM_WINDOW_ONLY"


class CustomDatasetProfileCreate(BaseModel):
    profile_id: Optional[str] = None
    display_name: str
    asset_class: str = "CUSTOM_INDUSTRIAL_MACHINE"
    description: Optional[str] = None
    timestamp_col: str = "timestamp"
    window_seconds: int = 300
    channels: List[Dict[str, Any]]
    operating_modes: List[str] = ["LOADED", "UNLOADED", "OFFLINE"]
    activate: bool = False


class InsurerOrgCreate(BaseModel):
    insurer_org_id: Optional[str] = None
    name: str
    industry: str = "Equipment Insurance"
    status: str = "ACTIVE"


class ActionStandardCreate(BaseModel):
    proposed_action: str
    standard_id: str
    version: str = "1.0.0-provisional"
    profile_id: str = "metropt3_air_compressor"
    required_channels: List[str]
    freshness_max_cycles: int = 90
    freshness_ttl_seconds: int = 900
    requires_independent_inspection: bool = False
    requires_verified_baseline: bool = False
    rule_source: str = "CLIENT_AGREED_STANDARD"


_SYSTEM_OR_LEGACY_TENANT_IDS = {"lotew_platform", "metro_insurer", "metro_ops"}
_STANDBY_DATASET_TENANT_IDS = {"hydraulic_lab", "scania_fleet", "petrobras_3w"}
_NON_CUSTOMER_INDUSTRIES = {
    "equipment insurance",
    "equipment underwriting",
    "rail & fleet underwriting",
    "transit risk assurance",
    "platform governance",
    "insurance",
}


def _is_customer_tenant(row: Dict[str, Any], *, include_deferred: bool = False) -> bool:
    tid = str(row.get("id") or "").strip()
    tid_upper = tid.upper()
    industry = str(row.get("industry") or "").strip().lower()
    access = str(row.get("access") or "").strip().upper()
    if tid in _SYSTEM_OR_LEGACY_TENANT_IDS or tid_upper.startswith("INS-") or industry in _NON_CUSTOMER_INDUSTRIES:
        return False
    if not include_deferred and (tid in _STANDBY_DATASET_TENANT_IDS or access == "DEFERRED"):
        return False
    return True


class WorkspaceStore:
    def __init__(self):
        self.sb = get_supabase_workspace_client()
        self.tenants: List[Dict[str, Any]] = [
            {"id": "lotew_platform", "name": "Lotew Platform Administration", "industry": "Platform Governance", "access": "Active"},
            {"id": "metro_porto", "name": "Metro do Porto — Fleet Engineering", "industry": "Rail Pneumatic Fleet", "access": "Active"},
            {"id": "INS-METRO-01", "name": "Transit Equipment Insurer", "industry": "Equipment Insurance", "access": "Active"},
            {"id": "INS-IBERIA-02", "name": "Iberian Rail Underwriters", "industry": "Rail & Fleet Underwriting", "access": "Active"},
            {"id": "INS-EURO-03", "name": "EuroTransit Risk Assurance", "industry": "Transit Risk Assurance", "access": "Active"},
            {"id": "hydraulic_lab", "name": "UCI Hydraulic Systems Test Rig", "industry": "Dataset benchmark (Deferred)", "access": "DEFERRED"},
        ]
        self.insurers: List[Dict[str, Any]] = [
            {"insurer_org_id": "INS-METRO-01", "name": "Transit Equipment Insurer", "industry": "Equipment Insurance", "status": "ACTIVE"},
            {"insurer_org_id": "INS-IBERIA-02", "name": "Iberian Rail Underwriters", "industry": "Rail & Fleet Underwriting", "status": "ACTIVE"},
            {"insurer_org_id": "INS-EURO-03", "name": "EuroTransit Risk Assurance", "industry": "Transit Risk Assurance", "status": "ACTIVE"},
        ]
        self.users: List[Dict[str, Any]] = [
            {"id": 1, "name": "Elena Vance (Platform Admin)", "email": "admin@lotew.io", "role": "admin", "tenant_id": "lotew_platform", "scope": "All Tenants", "user_scope": "PLATFORM_INTERNAL", "status": "ACTIVE", "active": "Active session"},
            {"id": 2, "name": "Carlos Mendes (Fleet Manager)", "email": "yard@metro-porto.example.test", "role": "yard", "tenant_id": "metro_porto", "scope": "metro_porto", "user_scope": "TENANT_SCOPED", "status": "ACTIVE", "active": "Active session"},
            {"id": 3, "name": "Sofia Almeida (Control Room Operator)", "email": "operator@metro-ops.example.test", "role": "operator", "tenant_id": "metro_porto", "scope": "metro_porto", "user_scope": "TENANT_SCOPED", "status": "ACTIVE", "active": "Active session"},
            # Inspector role commented out until client requests it
            # {"id": 4, "name": "Henrique Silva (Fleet Inspector)", "email": "inspector@metro-porto.example.test", "role": "inspector", "tenant_id": "metro_porto", "scope": "metro_porto", "user_scope": "TENANT_SCOPED", "status": "ACTIVE", "active": "Active session"},
            {"id": 5, "name": "Beatriz Costa (Transit Equipment Insurer)", "email": "claims@metro-insurer.example.test", "role": "insurer", "tenant_id": "INS-METRO-01", "scope": "INS-METRO-01", "user_scope": "TENANT_SCOPED", "insurer_org_id": "INS-METRO-01", "status": "ACTIVE", "active": "Active session"},
            {"id": 6, "name": "Mateus Ferreira (Iberian Rail Underwriters)", "email": "underwriting@iberian-rail.example.test", "role": "insurer", "tenant_id": "INS-IBERIA-02", "scope": "INS-IBERIA-02", "user_scope": "TENANT_SCOPED", "insurer_org_id": "INS-IBERIA-02", "status": "ACTIVE", "active": "Active session"},
            {"id": 7, "name": "Claire Moreau (EuroTransit Risk Assurance)", "email": "audit@eurotransit-risk.example.test", "role": "insurer", "tenant_id": "INS-EURO-03", "scope": "INS-EURO-03", "user_scope": "TENANT_SCOPED", "insurer_org_id": "INS-EURO-03", "status": "ACTIVE", "active": "Active session"},
        ]
        self.assets: List[Dict[str, Any]] = [
            {
                "asset_id": "APU-TRN-01",
                "tenant_id": "metro_porto",
                "tenant": "Metro do Porto — Fleet Engineering",
                "type": "Rotary Screw Air Compressor (APU)",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "LOADED",
                "components": ["Air Compressor", "Dryer Towers", "Oil Cooling Circuit", "Pneumatic Reservoirs"],
                "status": "Active",
                "last": "Apr 18 Episode · Window #4",
            },
            {
                "asset_id": "APU-TRN-02",
                "tenant_id": "metro_porto",
                "tenant": "Metro do Porto — Fleet Engineering",
                "type": "Rotary Screw Air Compressor (APU)",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "UNLOADED",
                "components": ["Air Compressor", "Dryer Towers", "Oil Cooling Circuit"],
                "status": "Active",
                "last": "Feb 1 Baseline · Window #1",
            },
            {
                "asset_id": "APU-TRN-03",
                "tenant_id": "metro_porto",
                "tenant": "Metro do Porto — Fleet Engineering",
                "type": "Rotary Screw Air Compressor (APU)",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "LOADED",
                "components": ["Air Compressor", "Dryer Valve DV", "LPS Switch"],
                "status": "In operation",
                "last": "Jul 15–16 Episode · Window #6",
            },
            {
                "asset_id": "APU-TRN-04",
                "tenant_id": "metro_porto",
                "tenant": "Metro do Porto — Fleet Engineering",
                "type": "Rotary Screw Air Compressor (APU)",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "SENSOR_GAP",
                "components": ["Air Compressor", "Oil Level Sensor"],
                "status": "Inspection due",
                "last": "Jun 5–8 Episode · Window #2",
            },
        ]
        self.baselines: Dict[str, Dict[str, Any]] = {
            "APU-TRN-01": {
                "asset_id": "APU-TRN-01",
                "baseline_id": "BL-APU01-v1",
                "profile_id": "metropt3_air_compressor",
                "cycle": 1,
                "baseline_version": "BL-APU01-v1",
                "validity_status": "VERIFIED",
                "maturation_stage": "STAGE_2_VERIFIED",
                "clean_active_windows": 24,
                "required_active_windows": 6,
                "independently_verified": True,
                "signoff_actor": "chief.engineer@metro-porto.example.test",
                "signoff_at": "2020-02-01T08:00:00Z",
                "note": "Healthy commissioning handover baseline (Feb 1, 2020 UCI MetroPT-3). Stage-2 BL-APU01-v2 tracks post-repair re-baselining.",
                "channels": [
                    {"channel": "TP2", "value": 9.12, "unit": "bar", "band": "7.5-9.8 bar (LOADED)"},
                    {"channel": "TP3", "value": 9.05, "unit": "bar", "band": "7.5-10.5 bar (LOADED)"},
                    {"channel": "DV_pressure", "value": -0.02, "unit": "bar", "band": "<= 0.50 bar"},
                    {"channel": "Oil_temperature", "value": 56.2, "unit": "degC", "band": "<= 75.0 degC"},
                    {"channel": "Motor_current", "value": 6.02, "unit": "A", "band": "5.0-8.8 A (LOADED)"},
                ],
            },
        }
        self.claims: List[Dict[str, Any]] = [
            {
                "claim_id": "CLM-APUTRN01-2020-04",
                "tenant_id": "metro_porto",
                "asset_id": "APU-TRN-01",
                "rental_party": "Metro do Porto — Line 3 Fleet",
                "component": "Air Leak / Pneumatic Pressure Loss (Apr 18, 2020)",
                "amount_demo_usd": 14200.0,
                "status": "Under Claim Replay Review · Apr 18 Episode",
                "incident_start_time": "2020-04-18T00:00:00Z",
                "incident_end_time": "2020-04-18T23:59:59Z",
                "lead_in_hours": 24,
                "assigned_insurer_id": "INS-METRO-01",
                "assigned_insurer_name": "Transit Equipment Insurer",
                "baseline_id": "BL-APU01-v1",
                "replay_scope": "CLAIM_WINDOW_ONLY",
            },
            {
                "claim_id": "CLM-APUTRN01-2020-07",
                "tenant_id": "metro_porto",
                "asset_id": "APU-TRN-01",
                "rental_party": "Metro do Porto — Line 3 Fleet",
                "component": "Air Leak & Jul 16 Maintenance (Jul 15 14:30–19:00; Maint. Jul 16 00:00)",
                "amount_demo_usd": 22800.0,
                "status": "Evidence Audit · Jul 15–16 Episode",
                "incident_start_time": "2020-07-15T14:30:00Z",
                "incident_end_time": "2020-07-16T04:00:00Z",
                "lead_in_hours": 24,
                "assigned_insurer_id": "INS-IBERIA-02",
                "assigned_insurer_name": "Iberian Rail Underwriters",
                "baseline_id": "BL-APU01-v1",
                "replay_scope": "CLAIM_WINDOW_ONLY",
            },
            {
                "claim_id": "CLM-APUTRN01-2020-06",
                "tenant_id": "metro_porto",
                "asset_id": "APU-TRN-01",
                "rental_party": "Metro do Porto — Line 3 Fleet",
                "component": "Air Leak (Jun 5 10:00–Jun 7 14:30) & Maint. Jun 8 16:00 — Return to Service",
                "amount_demo_usd": 9600.0,
                "status": "Post-Intervention Baseline v2 Review",
                "incident_start_time": "2020-06-05T10:00:00Z",
                "incident_end_time": "2020-06-08T23:59:59Z",
                "lead_in_hours": 24,
                "assigned_insurer_id": "INS-EURO-03",
                "assigned_insurer_name": "EuroTransit Risk Assurance",
                "baseline_id": "BL-APU01-v2",
                "replay_scope": "CLAIM_WINDOW_ONLY",
            },
        ]
        self.custom_standards: Dict[str, Dict[str, Any]] = {}
        self.custom_telemetry: Dict[str, Dict[str, Any]] = {}
        self.ingested_csv_hashes: Dict[tuple, Dict[str, str]] = {}
        self.operator_asset_assignments: Dict[str, List[str]] = {
            "APU-TRN-01": ["operator@metro-ops.example.test"],
            "APU-TRN-02": ["operator@metro-ops.example.test"],
        }


@lru_cache()
def get_workspace_store() -> WorkspaceStore:
    return WorkspaceStore()


def _list_users_raw(store: WorkspaceStore) -> List[Dict[str, Any]]:
    db_users = store.sb.fetch_users()
    if store.sb.connected and db_users is not None:
        store.users = db_users
        return db_users
    from ...services.auth_service import get_auth_service

    auth_users = get_auth_service()._users
    by_email = {str(u.get("email", "")).lower(): u for u in store.users}
    next_id = max((int(u.get("id") or 0) for u in store.users), default=0) + 1
    for email_key, au in auth_users.items():
        if email_key in by_email:
            by_email[email_key]["status"] = au.get("status", by_email[email_key].get("status", "ACTIVE"))
            continue
        store.users.append({
            "id": next_id,
            "name": au.get("full_name") or email_key,
            "email": email_key,
            "role": au.get("role", "yard"),
            "scope": au.get("tenant_id", "metro_porto"),
            "tenant_id": au.get("tenant_id", "metro_porto"),
            "user_scope": au.get("user_scope", "TENANT_SCOPED"),
            "insurer_org_id": au.get("insurer_org_id"),
            "status": au.get("status", "ACTIVE"),
            "active": "Pending invite" if str(au.get("status", "")).upper() == "PENDING" else "Active",
        })
        next_id += 1
    return store.users


def _list_claims_raw(store: WorkspaceStore) -> List[Dict[str, Any]]:
    db_claims = store.sb.fetch_claims()
    if store.sb.connected and db_claims is not None:
        store.claims = db_claims
        return db_claims
    return store.claims


def _list_tenants_raw(store: WorkspaceStore) -> List[Dict[str, Any]]:
    db_rows = store.sb.fetch_tenants()
    if store.sb.connected and db_rows is not None:
        store.tenants = db_rows
        return db_rows
    return store.tenants


def _list_assets_raw(
    store: WorkspaceStore,
    tenant_name: Optional[str] = None,
    include_deferred: bool = False,
) -> List[Dict[str, Any]]:
    db_assets = store.sb.fetch_assets()
    if store.sb.connected and db_assets is not None:
        assets = db_assets
        store.assets = db_assets
    else:
        assets = store.assets
    if not include_deferred:
        assets = [
            a for a in assets
            if str(a.get("status", "")).upper() != "DEFERRED" and a.get("asset_id") != "hydraulic_rig_01"
        ]
    if tenant_name:
        return [a for a in assets if a.get("tenant") == tenant_name or a.get("tenant_id") == tenant_name]
    return assets


def _insurer_can_access_claim(claim: Dict[str, Any], user: AuthUser) -> bool:
    if not user.insurer_org_id or claim.get("assigned_insurer_id") != user.insurer_org_id:
        return False
    reviewer = str(claim.get("assigned_reviewer_email") or "").strip().lower()
    if reviewer and reviewer != user.email.strip().lower():
        return False
    return True


def _allowed_asset_ids_for_insurer(current_user: AuthUser, store: WorkspaceStore) -> set:
    if not current_user.insurer_org_id:
        return set()
    claims = _list_claims_raw(store)
    return {
        str(c.get("asset_id"))
        for c in claims
        if _insurer_can_access_claim(c, current_user) and c.get("asset_id")
    }


def _get_asset_assignments_map(store: WorkspaceStore) -> Dict[str, List[str]]:
    valid_ops = {
        str(u.get("email") or "").strip().lower()
        for u in _list_users_raw(store)
        if str(u.get("role") or "").lower() == "operator"
    }
    if store.sb.connected:
        rows = store.sb.fetch_operator_asset_assignments()
        if rows is not None:
            mapping: Dict[str, List[str]] = {}
            for r in rows:
                aid = str(r.get("asset_id") or "").strip()
                op_email = str(r.get("operator_email") or "").strip().lower()
                if aid and op_email and (not valid_ops or op_email in valid_ops):
                    mapping.setdefault(aid, []).append(op_email)
            for aid in mapping:
                mapping[aid] = sorted(set(mapping[aid]))
            return mapping
    return {
        k: [e for e in v if not valid_ops or e.strip().lower() in valid_ops]
        for k, v in store.operator_asset_assignments.items()
    }


def _allowed_asset_ids_for_operator(current_user: AuthUser, store: WorkspaceStore) -> set:
    op_email = current_user.email.strip().lower()
    assignments_map = _get_asset_assignments_map(store)
    assets = _list_assets_raw(store, None, True)
    allowed: set = set()
    for a in assets:
        aid = str(a.get("asset_id") or "")
        if not aid or (a.get("tenant_id") or "metro_porto") != current_user.tenant_id:
            continue
        assigned = [e.strip().lower() for e in assignments_map.get(aid, [])]
        if op_email in assigned:
            allowed.add(aid)
            if aid == "APU-TRN-01":
                allowed.add("APU-01")
    return allowed


def _filter_assets_for_user(assets: List[Dict[str, Any]], current_user: AuthUser, store: WorkspaceStore) -> List[Dict[str, Any]]:
    if current_user.role == "admin":
        return assets
    if current_user.role == "insurer":
        allowed = _allowed_asset_ids_for_insurer(current_user, store)
        return [a for a in assets if a.get("asset_id") in allowed]
    if current_user.role == "operator":
        allowed = _allowed_asset_ids_for_operator(current_user, store)
        return [a for a in assets if a.get("asset_id") in allowed]
    return [
        a for a in assets
        if (a.get("tenant_id") or "metro_porto") == current_user.tenant_id
    ]


def _assert_asset_access(current_user: AuthUser, asset_id: str, store: WorkspaceStore) -> None:
    if current_user.role == "admin":
        return
    resolved = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    if current_user.role == "insurer":
        allowed = _allowed_asset_ids_for_insurer(current_user, store)
        if asset_id not in allowed and resolved not in allowed:
            raise HTTPException(status_code=403, detail=f"Insurer access denied for asset '{asset_id}'.")
        return
    assets = _list_assets_raw(store, None, True)
    matched = next((a for a in assets if a.get("asset_id") in (asset_id, resolved)), None)
    if matched and (matched.get("tenant_id") or "metro_porto") != current_user.tenant_id:
        raise HTTPException(status_code=403, detail=f"Cross-tenant access denied for asset '{asset_id}'.")
    if current_user.role == "operator":
        allowed = _allowed_asset_ids_for_operator(current_user, store)
        if asset_id not in allowed and resolved not in allowed:
            raise HTTPException(
                status_code=403,
                detail=f"Access denied: asset '{asset_id}' is not assigned to your operator account.",
            )


_HIDDEN_INTERNAL_ADMIN_EMAILS = {"krishnamaurya2204@gmail.com"}


@router.get("/admin/overview")
def admin_overview(
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    tenants = _list_tenants_raw(store)
    customer_tenants = [t for t in tenants if _is_customer_tenant(t, include_deferred=False)]
    assets = _list_assets_raw(store, tenant_name=None, include_deferred=False)
    users = [
        u for u in _list_users_raw(store)
        if str(u.get("email") or "").strip().lower() not in _HIDDEN_INTERNAL_ADMIN_EMAILS
    ]
    ev_stats = store.sb.count_evidence_streams() if store.sb.connected else None
    active_prof = get_dataset_profile_service().get_active_profile()
    return {
        "tenants_count": len(customer_tenants),
        "assets_count": len([a for a in assets if str(a.get("status", "")).upper() != "DEFERRED"]),
        "users_count": len(users),
        "sealed_records_count": len(pipeline.sealed_records),
        "evidence_streams_count": ev_stats["total"] if ev_stats else 0,
        "active_profile_id": active_prof.profile_id,
        "active_dataset": active_prof.display_name,
        "supabase_connected": store.sb.connected,
        "is_simulated_demo": False,
    }


@router.get("/tenants")
def list_tenants(
    customer_only: bool = Query(False, description="Exclude internal platform, insurer org, legacy, and optional standby tenants"),
    include_deferred: bool = Query(False, description="Include standby dataset benchmark tenants when customer_only=true"),
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    rows = _list_tenants_raw(store)
    if current_user.role != "admin":
        rows = [t for t in rows if t.get("id") == current_user.tenant_id]
    if customer_only:
        rows = [t for t in rows if _is_customer_tenant(t, include_deferred=include_deferred)]
    return rows


@router.post("/tenants")
def create_tenant(
    req: TenantCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    mgr_email = (req.manager_email or "").strip().lower()
    if mgr_email:
        from ...services.auth_service import get_auth_service

        existing_mgr = get_auth_service()._find_user(mgr_email)
        if existing_mgr:
            raise HTTPException(
                status_code=409,
                detail=f"An account for '{mgr_email}' already exists (status: {str(existing_mgr.get('status') or 'ACTIVE').upper()}). Use a different manager email.",
            )

    current = _list_tenants_raw(store)
    new_id = f"TEN-{len(current) + 1:03d}-{uuid4().hex[:4].upper()}"
    t = {"id": new_id, "name": req.name.strip(), "industry": req.industry.strip(), "access": req.access.strip()}
    store.tenants.append(t)
    store.sb.insert_tenant(t["id"], t["name"], t["industry"], t["access"])
    if mgr_email:
        from ...services.auth_service import get_auth_service

        mgr_name = (req.manager_name or mgr_email.split("@")[0]).strip()
        manager_invite = get_auth_service().create_invite(
            actor=current_user,
            email=mgr_email,
            full_name=mgr_name,
            role="yard",
            tenant_id=t["id"],
        )
        return {**t, "manager_invite": manager_invite}
    return t


_DEFERRED_BENCHMARK_PROFILE_IDS = {"uci_hydraulic_test_bench", "scania_fleet", "petrobras_3w"}


@router.get("/datasets")
def list_datasets(
    include_deferred: bool = Query(False),
    store: WorkspaceStore = Depends(get_workspace_store),
) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    profiles = prof_svc.list_profiles(include_deferred=True)
    if not include_deferred:
        hide_builtin_metro = not get_settings().SEED_DEMO_DATA
        profiles = [
            p for p in profiles
            if p.profile_id not in _DEFERRED_BENCHMARK_PROFILE_IDS
            and str(p.status or "").upper() != "DEFERRED"
            and not (hide_builtin_metro and p.profile_id == "metropt3_air_compressor" and not p.is_active)
        ]
    active = prof_svc.get_active_profile()
    ev_stats = store.sb.count_evidence_streams() if store.sb.connected else None
    ev_count = ev_stats["total"] if ev_stats else 0

    tenants_by_id = {
        str(t.get("id") or ""): str(t.get("name") or "")
        for t in _list_tenants_raw(store)
        if t.get("id") and t.get("name")
    }
    tenant_map = {
        "metropt3_air_compressor": tenants_by_id.get("metro_porto", "Metro do Porto — Fleet Engineering"),
        "uci_hydraulic_test_bench": tenants_by_id.get("hydraulic_lab", "Hydraulic Demo Lab"),
        "scania_fleet": tenants_by_id.get("scania_fleet", "SCANIA Commercial Fleet"),
        "petrobras_3w": tenants_by_id.get("petrobras_3w", "Petrobras Offshore Operations"),
    }
    format_map = {
        "metropt3_air_compressor": "CSV / ZSTD Parquet (~10s raw, 5m windows)",
        "uci_hydraulic_test_bench": "TXT / Parquet (100Hz/10Hz/1Hz)",
        "scania_fleet": "CSV Operational Histograms (Deferred)",
        "petrobras_3w": "Parquet / CSV Subsea Transients (Deferred)",
    }
    records_map = {
        "metropt3_air_compressor": f"1,516,948 master CSV rows · 44,518 episode rows ({ev_count:,} synced)",
        "uci_hydraulic_test_bench": "2,205 cycles (Deferred)",
        "scania_fleet": "Deferred (Awaiting workshop & counter alignment)",
        "petrobras_3w": "Deferred (Portability benchmark)",
    }

    datasets_list = [
        {
            "profile_id": p.profile_id,
            "name": p.display_name,
            "tenant": tenant_map.get(p.profile_id, "Industrial Tenant"),
            "format": format_map.get(p.profile_id, "CSV / Parquet"),
            "records": records_map.get(p.profile_id, "Deferred"),
            "status": "PILOT_ENABLED" if p.is_active else p.status,
            "asset_class": p.asset_class,
            "provisional_status": p.provisional_status,
            "window_config": p.window_config.model_dump(mode="json"),
        }
        for p in profiles
    ]
    if not profiles:
        return {
            "pilot_enabled": None,
            "active_profile_id": None,
            "active_profile_ids": [],
            "active_profile": None,
            "profiles": [],
            "episodes": [],
            "datasets": [],
        }
    return {
        "pilot_enabled": active.display_name,
        "active_profile_id": active.profile_id,
        "active_profile_ids": [p.profile_id for p in profiles if p.is_active],
        "active_profile": active.model_dump(mode="json"),
        "profiles": [p.model_dump(mode="json") for p in profiles],
        "episodes": list(METROPT_EPISODES.values()),
        "datasets": datasets_list,
    }


@router.post("/datasets/{profile_id}/activate")
def activate_dataset_profile(
    profile_id: str,
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    try:
        activated = prof_svc.activate_profile(profile_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    all_profiles = prof_svc.list_profiles(include_deferred=True)
    primary = prof_svc.get_active_profile()
    return {
        "status": "ACTIVATED",
        "profile_id": activated.profile_id,
        "active_profile_id": primary.profile_id,
        "active_profile_ids": [p.profile_id for p in all_profiles if p.is_active],
        "active_profile": activated.model_dump(mode="json"),
    }


@router.post("/datasets/{profile_id}/deactivate")
def deactivate_dataset_profile(
    profile_id: str,
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    try:
        deactivated = prof_svc.deactivate_profile(profile_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except RuntimeError as re_err:
        raise HTTPException(status_code=400, detail=str(re_err))
    all_profiles = prof_svc.list_profiles(include_deferred=True)
    primary = prof_svc.get_active_profile()
    return {
        "status": "DEACTIVATED",
        "profile_id": deactivated.profile_id,
        "active_profile_id": primary.profile_id,
        "active_profile_ids": [p.profile_id for p in all_profiles if p.is_active],
        "active_profile": primary.model_dump(mode="json"),
    }


def _find_duplicate_csv_ingest_by_sha(
    store: WorkspaceStore,
    tenant_id: str,
    csv_sha: str,
) -> tuple:
    clean_tid = tenant_id.strip()
    if not clean_tid:
        return csv_sha, None
    hit = store.ingested_csv_hashes.get((clean_tid, csv_sha))
    if hit:
        return csv_sha, hit
    if store.sb.connected:
        db_hit = store.sb.find_ingested_csv_by_hash(clean_tid, csv_sha)
        if db_hit:
            return csv_sha, db_hit
    return csv_sha, None


def _find_duplicate_csv_ingest(
    store: WorkspaceStore,
    tenant_id: str,
    raw_bytes: bytes,
) -> tuple:
    return _find_duplicate_csv_ingest_by_sha(store, tenant_id, hashlib.sha256(raw_bytes).hexdigest())


@router.post("/datasets/preview-csv")
async def preview_custom_csv(
    file: UploadFile = File(...),
    tenant_id: Optional[str] = Form(None),
    store: WorkspaceStore = Depends(get_workspace_store),
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    """Stream-hash the full upload while buffering only the first ~1MB for fast schema preview."""
    max_preview_bytes = 1024 * 1024
    hasher = hashlib.sha256()
    sample_chunks: List[bytes] = []
    sample_len = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        hasher.update(chunk)
        if sample_len < max_preview_bytes:
            take = chunk[: max_preview_bytes - sample_len]
            sample_chunks.append(take)
            sample_len += len(take)

    sample_bytes = b"".join(sample_chunks)
    if sample_len >= max_preview_bytes:
        last_nl = sample_bytes.rfind(b"\n")
        if last_nl > 0:
            sample_bytes = sample_bytes[:last_nl]

    try:
        res = preview_csv_bytes(sample_bytes, filename=file.filename or "dataset.csv")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    csv_sha, dup = _find_duplicate_csv_ingest_by_sha(store, tenant_id or "", hasher.hexdigest())
    res["raw_csv_sha256"] = csv_sha
    res["duplicate_for_tenant"] = bool(dup)
    res["duplicate_asset_id"] = dup.get("asset_id") if dup else None
    return res


@router.post("/datasets/profiles")
def save_custom_dataset_profile(
    req: CustomDatasetProfileCreate,
    current_user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    import re
    prof_svc = get_dataset_profile_service()
    clean_display = req.display_name.strip()
    if not clean_display:
        raise HTTPException(status_code=400, detail="Dataset profile name is required.")

    existing_profiles = prof_svc.list_profiles(include_deferred=True)
    existing_ids_low = {p.profile_id.lower() for p in existing_profiles}
    if any(p.display_name.strip().lower() == clean_display.lower() for p in existing_profiles):
        raise HTTPException(
            status_code=409,
            detail=f"Dataset profile '{clean_display}' already exists. Use a different dataset profile name.",
        )
    if req.profile_id and req.profile_id.strip().lower() in existing_ids_low:
        raise HTTPException(
            status_code=409,
            detail=f"Dataset profile ID '{req.profile_id.strip()}' already exists.",
        )

    base_slug = (req.profile_id or re.sub(r"[^a-z0-9]+", "_", clean_display.lower()).strip("_")[:42])
    if not base_slug:
        base_slug = f"custom_dataset_{uuid4().hex[:6]}"
    slug = base_slug
    while slug.lower() in existing_ids_low:
        slug = f"{base_slug[:35]}_{uuid4().hex[:5]}"
    channel_specs: List[ChannelSpec] = []
    chart_primary: List[str] = []
    thresholds: Dict[str, Any] = {}
    for ch in req.channels:
        name = str(ch.get("channel_name") or ch.get("name") or "").strip()
        if not name:
            continue
        unit = str(ch.get("unit") or "").strip()
        role = str(ch.get("role") or "primary").strip()
        safe_min = float(ch["safe_min"]) if ch.get("safe_min") not in (None, "") else None
        safe_max = float(ch["safe_max"]) if ch.get("safe_max") not in (None, "") else None
        channel_specs.append(
            ChannelSpec(
                channel=name,
                label=str(ch.get("label") or name),
                unit=unit,
                component=str(ch.get("component") or "primary_system").strip() or "primary_system",
                role=role,
                safe_min=safe_min,
                safe_max=safe_max,
            )
        )
        if len(chart_primary) < 2 and role in {"primary", "secondary"}:
            chart_primary.append(name)
        if safe_min is not None or safe_max is not None:
            thresholds[name] = {"min": safe_min, "max": safe_max, "unit": unit}

    if not channel_specs:
        raise HTTPException(status_code=400, detail="At least one sensor channel mapping is required.")
    if not chart_primary:
        chart_primary = [c.channel for c in channel_specs[:2]]

    prof = DatasetProfile(
        profile_id=slug,
        display_name=req.display_name.strip(),
        asset_class=req.asset_class.strip() or "CUSTOM_INDUSTRIAL_MACHINE",
        adapter_key="dynamic_csv",
        is_active=req.activate,
        status="ACTIVE" if req.activate else "STANDBY",
        provisional_status="CUSTOM_USER_DEFINED",
        provisional_notes=req.description or f"Timestamp column: {req.timestamp_col}; window: {req.window_seconds}s",
        channels=channel_specs,
        operating_modes=req.operating_modes or ["LOADED", "UNLOADED", "OFFLINE"],
        chart_primary_channels=chart_primary,
        default_thresholds=thresholds,
        window_config=WindowConfig(
            sampling_interval_seconds=10,
            window_duration_seconds=req.window_seconds,
            replay_point_resolution_seconds=max(10, req.window_seconds // 6),
        ),
        action_standard_ids=["STD-COMP-INSP-v1", "STD-COMP-CONT-v1"],
        source_type="CUSTOM_CSV",
        created_by=current_user.email,
    )
    saved = prof_svc.save_custom_profile(prof, activate=req.activate)
    return {
        "status": "SAVED",
        "profile": saved.model_dump(mode="json"),
    }


def _derive_dataset_entity_name(filename: Optional[str], fallback: Optional[str] = None) -> str:
    """Derive a default asset/component name from a dataset filename (e.g. MetroPT3(AirCompressor).csv -> AirCompressor)."""
    raw_name = (filename or "").strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    stem = re.sub(r"\.[^.]+$", "", raw_name).strip()
    if stem and stem.lower() not in {"dataset", "upload", "data", "telemetry"}:
        parens = [p.strip() for p in re.findall(r"\(([^)]+)\)", stem) if p.strip() and not p.strip().isdigit()]
        if parens:
            cleaned = re.sub(r"[_-]+", " ", parens[0]).strip()
            if cleaned:
                return cleaned
        cleaned_stem = re.sub(r"[_-]+", " ", stem).strip()
        if cleaned_stem:
            return cleaned_stem
    return (fallback or "").strip()


@router.post("/datasets/profiles/{profile_id}/ingest-csv")
async def ingest_custom_csv_for_profile(
    profile_id: str,
    file: UploadFile = File(...),
    tenant_id: str = Form("metro_porto"),
    asset_id: Optional[str] = Form(None),
    asset_name: Optional[str] = Form(None),
    asset_type: str = Form("Custom Industrial Machine"),
    timestamp_col: str = Form("timestamp"),
    channel_mappings_json: str = Form("[]"),
    components_json: Optional[str] = Form(None),
    window_seconds: int = Form(300),
    register_asset: bool = Form(True),
    store: WorkspaceStore = Depends(get_workspace_store),
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    prof = prof_svc.get_profile(profile_id)
    if not prof:
        raise HTTPException(status_code=404, detail=f"Dataset profile '{profile_id}' not found.")

    raw_bytes = await file.read()
    clean_tenant_id = tenant_id.strip() or "metro_porto"
    csv_sha, dup_csv = _find_duplicate_csv_ingest(store, clean_tenant_id, raw_bytes)
    if dup_csv:
        raise HTTPException(
            status_code=409,
            detail=f"This exact CSV dataset has already been imported for tenant '{clean_tenant_id}' (asset: {dup_csv.get('asset_id')}).",
        )

    derived_dataset_name = _derive_dataset_entity_name(file.filename, fallback=prof.display_name)
    existing_assets = _list_assets_raw(store, include_deferred=True)
    existing_ids_lower = {str(x.get("asset_id") or "").strip().lower() for x in existing_assets if x.get("asset_id")}
    explicit_asset_id = (asset_id or "").strip()
    if explicit_asset_id:
        if register_asset and (
            explicit_asset_id.lower() in existing_ids_lower
            or (store.sb.connected and store.sb.asset_id_exists(explicit_asset_id))
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Asset ID '{explicit_asset_id}' already exists.",
            )
        resolved_asset_id = explicit_asset_id
    else:
        if not (asset_name or "").strip() and not derived_dataset_name and not (asset_type or "").strip():
            raise HTTPException(status_code=400, detail="Target asset name is required.")
        resolved_asset_id = _generate_unique_asset_id(existing_ids_lower)
        while store.sb.connected and store.sb.asset_id_exists(resolved_asset_id):
            existing_ids_lower.add(resolved_asset_id.lower())
            resolved_asset_id = _generate_unique_asset_id(existing_ids_lower)

    resolved_asset_name = (
        (asset_name or "").strip()
        or derived_dataset_name
        or (asset_type or "").strip()
        or resolved_asset_id
    )

    try:
        parsed_map = json.loads(channel_mappings_json) if channel_mappings_json else []
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid channel_mappings_json payload.") from exc

    if not parsed_map:
        parsed_map = [
            {"csv_col": ch.channel, "channel_name": ch.channel, "unit": ch.unit}
            for ch in prof.channels
        ]

    try:
        adapter = DynamicCSVAdapter()
        res = adapter.ingest_csv_to_windows(
            raw_bytes=raw_bytes,
            filename=file.filename or "dataset.csv",
            profile=prof,
            tenant_id=clean_tenant_id,
            asset_id=resolved_asset_id,
            timestamp_col=timestamp_col.strip(),
            channel_mappings=parsed_map,
            window_seconds=window_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    store.ingested_csv_hashes[(clean_tenant_id, csv_sha)] = {
        "asset_id": resolved_asset_id,
        "raw_file_name": file.filename or "dataset.csv",
    }

    if register_asset:
        resolved_components: List[str] = []
        if components_json:
            try:
                raw_comps = json.loads(components_json)
                if isinstance(raw_comps, list):
                    seen_c = set()
                    for item in raw_comps:
                        clean_c = str(item).strip()
                        if clean_c and clean_c.lower() not in seen_c:
                            seen_c.add(clean_c.lower())
                            resolved_components.append(clean_c)
            except json.JSONDecodeError:
                pass
        if not resolved_components:
            seen_mapped = set()
            for m in parsed_map:
                mc = str(m.get("component") or "").strip()
                if mc and mc.lower() != "primary_system" and mc.lower() not in seen_mapped:
                    seen_mapped.add(mc.lower())
                    resolved_components.append(mc)
        if not resolved_components:
            default_component = derived_dataset_name or resolved_asset_name
            resolved_components = [default_component] if default_component else ["AirCompressor"]
        asset_row = {
            "asset_id": resolved_asset_id,
            "asset_name": resolved_asset_name,
            "tenant": clean_tenant_id,
            "tenant_id": clean_tenant_id,
            "type": asset_type.strip() or prof.display_name,
            "profile_id": prof.profile_id,
            "operating_context": prof.operating_modes[0] if prof.operating_modes else "LOADED",
            "components": resolved_components,
            "status": "Active",
            "last": f"CSV Ingest · {res['windows_created']} windows",
        }
        store.assets = [a for a in store.assets if a["asset_id"] != asset_row["asset_id"]] + [asset_row]
        store.sb.upsert_asset(
            asset_id=asset_row["asset_id"],
            tenant_name=clean_tenant_id,
            asset_type=asset_row["type"],
            components=asset_row["components"],
            status="ACTIVE",
            profile_id=prof.profile_id,
            operating_context=asset_row["operating_context"],
            asset_name=resolved_asset_name,
        )

    # Cache live telemetry snapshot for immediate operator inspection (works offline & across profiles)
    wp_list = res.get("windows_preview") or []
    if wp_list:
        latest_wp = wp_list[-1]
        ch_vals = latest_wp.get("channels") or {}
        store.custom_telemetry[resolved_asset_id] = {
            "asset_id": resolved_asset_id,
            "profile_id": prof.profile_id,
            "episode_id": None,
            "operating_context": prof.operating_modes[0] if prof.operating_modes else "LOADED",
            "wait_restrictions": [],
            "cycle": latest_wp.get("cycle_id", 1),
            "timestamp": latest_wp.get("event_time"),
            "provenance_group": "CUSTOM_CSV_GATEWAY",
            "source_count": 1,
            "source_backed_by": f"custom_csv:{res.get('filename', 'upload.csv')}",
            "chart_channels": prof.chart_primary_channels,
            "channels": [
                {
                    "channel": c.channel,
                    "value": ch_vals[c.channel],
                    "unit": c.unit,
                    "delta_pct": 0.0,
                }
                for c in prof.channels
                if c.channel in ch_vals and ch_vals[c.channel] is not None
            ],
            "history_series": [
                {
                    "cycle": w["cycle_id"],
                    "timestamp": w["event_time"],
                    "operating_context": prof.operating_modes[0] if prof.operating_modes else "LOADED",
                    "values": w["channels"],
                }
                for w in wp_list
            ],
        }
    return {**res, "asset_id": resolved_asset_id, "asset_name": resolved_asset_name}


@router.get("/assets")
def list_assets(
    tenant_name: Optional[str] = Query(None),
    include_deferred: bool = Query(False),
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    assets = _list_assets_raw(store, tenant_name=tenant_name, include_deferred=include_deferred)
    filtered = _filter_assets_for_user(assets, current_user, store)
    assignments_map = _get_asset_assignments_map(store)
    return [
        {**a, "assigned_operators": list(assignments_map.get(str(a.get("asset_id") or ""), []))}
        for a in filtered
    ]


def _generate_unique_asset_id(existing_ids_lower: set) -> str:
    seq = len(existing_ids_lower) + 1
    while True:
        candidate = f"AST-{seq:03d}-{uuid4().hex[:4].upper()}"
        if candidate.lower() not in existing_ids_lower:
            return candidate
        seq += 1


@router.post("/assets")
def create_asset(
    req: AssetCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    profile = prof_svc.get_profile(req.profile_id) if req.profile_id else prof_svc.get_active_profile()
    if profile is None:
        profile = prof_svc.get_active_profile()

    existing_assets = _list_assets_raw(store, include_deferred=True)
    existing_ids_lower = {str(x.get("asset_id") or "").strip().lower() for x in existing_assets if x.get("asset_id")}

    explicit_id = (req.asset_id or "").strip()
    if explicit_id:
        if explicit_id.lower() in existing_ids_lower or (store.sb.connected and store.sb.asset_id_exists(explicit_id)):
            raise HTTPException(
                status_code=409,
                detail=f"Asset ID '{explicit_id}' already exists.",
            )
        resolved_asset_id = explicit_id
    else:
        if not (req.asset_name or "").strip():
            raise HTTPException(status_code=400, detail="Asset Name is required.")
        resolved_asset_id = _generate_unique_asset_id(existing_ids_lower)
        while store.sb.connected and store.sb.asset_id_exists(resolved_asset_id):
            existing_ids_lower.add(resolved_asset_id.lower())
            resolved_asset_id = _generate_unique_asset_id(existing_ids_lower)

    resolved_asset_name = (req.asset_name or "").strip() or resolved_asset_id
    scoped_tenant_name = req.tenant_name.strip()
    resolved_tenant_id = store.sb.ensure_tenant(scoped_tenant_name) if store.sb.connected else (
        next((t["id"] for t in store.tenants if t["name"] == scoped_tenant_name or t["id"] == scoped_tenant_name), scoped_tenant_name)
    )
    a = {
        "asset_id": resolved_asset_id,
        "asset_name": resolved_asset_name,
        "tenant_id": resolved_tenant_id,
        "tenant": scoped_tenant_name,
        "type": req.asset_type.strip() or profile.display_name,
        "profile_id": profile.profile_id,
        "operating_context": profile.operating_modes[0] if profile.operating_modes else "LOADED",
        "components": [c.strip() for c in req.components if c.strip()] or ["Air Compressor", "Dryer Towers"],
        "status": "Active",
        "last": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "assigned_operators": [],
    }
    store.assets.insert(0, a)
    store.sb.upsert_asset(
        a["asset_id"],
        a["tenant"],
        a["type"],
        a["components"],
        a["status"],
        profile_id=a["profile_id"],
        operating_context=a["operating_context"],
        asset_name=a["asset_name"],
    )
    if a["asset_id"] not in store.baselines:
        default_channels = [
            {
                "channel": ch.channel,
                "value": round((ch.safe_loaded[0] + ch.safe_loaded[1]) / 2.0, 2) if ch.safe_loaded else (ch.safe_min or 0.0),
                "unit": ch.unit,
                "band": f"{ch.safe_loaded[0]}-{ch.safe_loaded[1]} {ch.unit}" if ch.safe_loaded else f"<= {ch.safe_max} {ch.unit}",
            }
            for ch in profile.channels[:5]
        ]
        tenant_id = resolved_tenant_id if store.sb.connected else "metro_porto"
        store.baselines[a["asset_id"]] = store.sb.upsert_baseline(
            tenant_id=tenant_id,
            asset_id=a["asset_id"],
            cycle=1,
            channels=default_channels,
            note="Initial onboarding baseline captured; unverified until independent inspection.",
        )
    return a


@router.post("/assets/{asset_id}/components")
def append_asset_components(
    asset_id: str,
    req: AssetComponentsAppend,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    assets = _list_assets_raw(store, include_deferred=True)
    target = next((a for a in assets if a.get("asset_id") == asset_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Asset '{asset_id}' not found.")

    existing_list = [str(c).strip() for c in (target.get("components") or []) if str(c).strip()]
    existing_lower = {c.lower() for c in existing_list}

    to_add: List[str] = []
    seen_new_lower: set = set()
    for raw in req.components:
        clean = raw.strip()
        if not clean:
            continue
        low = clean.lower()
        if low in existing_lower or low in seen_new_lower:
            continue
        seen_new_lower.add(low)
        to_add.append(clean)

    if not to_add:
        raise HTTPException(
            status_code=400,
            detail="Provide at least one new component that is not already assigned to this asset.",
        )

    merged = [*existing_list, *to_add]
    now_label = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    target["components"] = merged
    target["last"] = now_label
    for idx, mem_asset in enumerate(store.assets):
        if mem_asset.get("asset_id") == asset_id and mem_asset.get("tenant_id") == target.get("tenant_id"):
            store.assets[idx] = {**mem_asset, "components": merged, "last": now_label}

    if store.sb.connected:
        store.sb.append_asset_components(
            tenant_id=str(target.get("tenant_id") or ""),
            asset_id=asset_id,
            new_components=to_add,
            merged_components=merged,
        )

    assignments_map = _get_asset_assignments_map(store)
    return {
        **target,
        "assigned_operators": list(assignments_map.get(asset_id, [])),
    }


@router.get("/assets/{asset_id}/baseline")
def get_asset_baseline(
    asset_id: str,
    version: Optional[str] = Query(None, description="Optional baseline version e.g. v2 or BL-APU01-v2"),
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    _assert_asset_access(current_user, asset_id, store)
    resolved_asset_id = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    if version and ("v2" in version.lower()):
        if resolved_asset_id == "APU-TRN-01" and "BL-APU01-v2" in pipeline.baselines:
            bl = pipeline.baselines["BL-APU01-v2"]
            return {
                "asset_id": asset_id,
                "baseline_id": bl.baseline_id,
                "profile_id": bl.profile_id,
                "cycle": bl.clean_active_windows,
                "baseline_version": bl.baseline_version,
                "validity_status": bl.validity_status.value,
                "maturation_stage": bl.maturation_stage,
                "clean_active_windows": bl.clean_active_windows,
                "required_active_windows": bl.required_active_windows,
                "intervention_documented": bl.intervention_documented,
                "intervention_reference": bl.intervention_reference,
                "inspection_requirements_satisfied": bl.inspection_requirements_satisfied,
                "independently_verified": bl.independently_verified,
                "signoff_actor": bl.signoff_actor,
                "signoff_at": bl.signoff_at.isoformat() if bl.signoff_at else None,
                "signoff_is_simulated": bl.signoff_is_simulated,
                "note": bl.baseline_origin,
                "channels": store.baselines.get("APU-TRN-01", {}).get("channels", []),
            }
        db_bl = store.sb.fetch_baseline(resolved_asset_id) if store.sb.connected else None
        if db_bl and "v2" in str(db_bl.get("baseline_version") or "").lower():
            return db_bl
        raise HTTPException(status_code=404, detail=f"Post-repair Baseline v2 not yet established for '{asset_id}'.")

    if store.sb.connected:
        db_bl = store.sb.fetch_baseline(resolved_asset_id)
        if db_bl:
            return db_bl

    if resolved_asset_id in store.baselines:
        return store.baselines[resolved_asset_id]

    assets = _list_assets_raw(store, None, True)
    if any(a["asset_id"] in (asset_id, resolved_asset_id) for a in assets):
        return {
            "asset_id": asset_id,
            "baseline_id": f"BL-{asset_id}-v1",
            "profile_id": get_dataset_profile_service().get_profile_for_asset(resolved_asset_id).profile_id,
            "cycle": 1,
            "baseline_version": f"BL-{asset_id}-v1",
            "validity_status": "UNVERIFIED_STABILITY",
            "maturation_stage": "STAGE_1_COLLECTING_WINDOWS",
            "clean_active_windows": 0,
            "required_active_windows": 6,
            "independently_verified": False,
            "note": "Initial compressor baseline record; no whole-machine certification implied.",
            "channels": store.baselines["APU-TRN-01"]["channels"],
        }
    raise HTTPException(status_code=404, detail=f"Baseline for {asset_id} not found")


@router.post("/assets/{asset_id}/baseline")
def create_or_update_baseline(
    asset_id: str,
    req: BaselineCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, Any]:
    _assert_asset_access(current_user, asset_id, store)
    resolved_asset_id = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    channels = req.channels or store.baselines["APU-TRN-01"]["channels"]
    tenant_id = "metro_porto"
    if store.sb.connected:
        assets = _list_assets_raw(store, None, True)
        matched = next((a for a in assets if a["asset_id"] in (asset_id, resolved_asset_id)), None)
        if matched and matched.get("tenant_id"):
            tenant_id = str(matched["tenant_id"])
    bl = store.sb.upsert_baseline(tenant_id=tenant_id, asset_id=resolved_asset_id, cycle=req.cycle, channels=channels, note=req.note)
    store.baselines[resolved_asset_id] = bl
    return bl


@router.get("/assets/{asset_id}/assignments")
def get_asset_assignments(
    asset_id: str,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, Any]:
    _assert_asset_access(current_user, asset_id, store)
    resolved_asset = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    assets = _list_assets_raw(store, None, True)
    matched = next((a for a in assets if a.get("asset_id") in (asset_id, resolved_asset)), None)
    if not matched:
        raise HTTPException(status_code=404, detail=f"Asset '{asset_id}' not found.")
    assignments_map = _get_asset_assignments_map(store)
    return {
        "asset_id": str(matched["asset_id"]),
        "tenant_id": str(matched.get("tenant_id") or "metro_porto"),
        "operator_emails": list(assignments_map.get(str(matched["asset_id"]), [])),
    }


@router.put("/assets/{asset_id}/assignments")
def update_asset_assignments(
    asset_id: str,
    req: AssetAssignmentsUpdate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, Any]:
    _assert_asset_access(current_user, asset_id, store)
    resolved_asset = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    assets = _list_assets_raw(store, None, True)
    matched = next((a for a in assets if a.get("asset_id") in (asset_id, resolved_asset)), None)
    if not matched:
        raise HTTPException(status_code=404, detail=f"Asset '{asset_id}' not found.")
    asset_tenant = str(matched.get("tenant_id") or "metro_porto")
    canonical_asset_id = str(matched["asset_id"])

    users = _list_users_raw(store)
    by_email = {str(u.get("email") or "").strip().lower(): u for u in users}
    normalized = sorted({e.strip().lower() for e in req.operator_emails if e and e.strip()})
    for op_email in normalized:
        u = by_email.get(op_email)
        if (
            not u
            or str(u.get("role") or "").lower() != "operator"
            or str(u.get("status") or "").upper() != "ACTIVE"
        ):
            raise HTTPException(
                status_code=400,
                detail=f"User '{op_email}' is not an active Fleet Operator account.",
            )
        u_tenant = str(u.get("tenant_id") or "")
        if u_tenant and u_tenant != asset_tenant:
            raise HTTPException(
                status_code=403,
                detail=f"Cannot assign cross-tenant operator '{op_email}' to asset '{canonical_asset_id}'.",
            )

    store.operator_asset_assignments[canonical_asset_id] = normalized
    store.sb.replace_asset_operator_assignments(
        tenant_id=asset_tenant,
        asset_id=canonical_asset_id,
        operator_emails=normalized,
        assigned_by=current_user.email,
    )
    return {
        "asset_id": canonical_asset_id,
        "tenant_id": asset_tenant,
        "operator_emails": normalized,
    }


@router.post("/assets/{asset_id}/baseline/verify-signoff", response_model=PostRepairSignoffResponse)
def verify_baseline_signoff(
    asset_id: str,
    req: PostRepairSignoffRequest,
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(require_roles("admin")),  # "inspector" commented out until client requests it
) -> PostRepairSignoffResponse:
    _assert_asset_access(current_user, asset_id, store)
    """
    Stage-2 Post-Repair Baseline v2 independent sign-off endpoint.
    Advances maturation ONLY when Stage 1 clean active windows + independent sign-off are satisfied.
    """
    resolved_asset = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    checked = pipeline.verify_baseline_v2_signoff(
        asset_id=resolved_asset,
        baseline_id=req.baseline_id,
        verifier_id=current_user.email,
        approve=req.approve,
        is_simulated=req.is_simulated,
        intervention_documented=req.intervention_documented,
        intervention_reference=req.intervention_reference,
        inspection_requirements_satisfied=req.inspection_requirements_satisfied,
    )
    event_type = "BASELINE_V2_SIGNOFF" if req.approve else "BASELINE_V2_REVIEW_REQUIRED"
    get_supabase_workspace_client().insert_linked_event(
        event_id=f"signoff_{uuid4().hex[:10]}",
        record_id=checked.baseline_id,
        event_type=event_type,
        detail=f"{req.notes or 'Post-repair inspection recorded'} ({checked.clean_active_windows}/{checked.required_active_windows} clean windows){' [SIMULATED]' if req.is_simulated else ''}",
        recorded_by=current_user.email,
    )
    is_promoted = checked.validity_status.value == "VERIFIED"
    if not req.approve:
        msg = f"{checked.baseline_id} marked REVIEW_REQUIRED by {current_user.email}."
    elif is_promoted:
        msg = f"{checked.baseline_id} verified and promoted ({checked.clean_active_windows}/{checked.required_active_windows} LOADED windows)."
    else:
        msg = f"Technical sign-off recorded for {checked.baseline_id}; pending review until all 4 Baseline v2 conditions are satisfied."
    return PostRepairSignoffResponse(
        baseline_id=checked.baseline_id,
        asset_id=checked.asset_id,
        validity_status=checked.validity_status.value,
        maturation_stage=checked.maturation_stage,
        clean_active_windows=checked.clean_active_windows,
        required_active_windows=checked.required_active_windows,
        intervention_documented=checked.intervention_documented,
        intervention_reference=checked.intervention_reference,
        inspection_requirements_satisfied=checked.inspection_requirements_satisfied,
        independently_verified=checked.independently_verified,
        signoff_actor=checked.signoff_actor,
        signoff_at=checked.signoff_at,
        signoff_is_simulated=checked.signoff_is_simulated,
        message=msg,
    )


_METROPT_CACHE_LOCK = threading.Lock()
_METROPT_TELEMETRY_CACHE: Dict[tuple, Dict[str, Any]] = {}


def _metropt_episode_telemetry(asset_id: str, episode: str = "APR_18") -> Dict[str, Any]:
    """Extracts genuine UCI MetroPT-3 telemetry channels & ~10s replay trend for live operator display."""
    cache_key = (asset_id, episode or "APR_18")
    with _METROPT_CACHE_LOCK:
        cached = _METROPT_TELEMETRY_CACHE.get(cache_key)
    if cached is not None:
        return copy.deepcopy(cached)
    settings = get_settings()
    adapter = MetroPTAdapter(settings.get_metropt_data_path())
    profile = get_dataset_profile_service().get_profile_for_asset(asset_id)

    ep_map = {
        "APU-TRN-01": episode or "APR_18",
        "APU-TRN-02": "FEB_HEALTHY",
        "APU-TRN-03": "JUL_15_16",
        "APU-TRN-04": "JUN_05_08",
        "APU-01": episode or "APR_18",
        "APU-02": "FEB_HEALTHY",
        "APU-03": "JUL_15_16",
        "APU-04": "JUN_05_08",
    }
    raw_ep = ep_map.get(asset_id, episode or "APR_18")
    ep_key = "JUL_15_16" if raw_ep == "MAY_29" else raw_ep
    try:
        df = adapter.load_episode_dataframe(episode_id=ep_key)
    except Exception:
        df = None

    if df is not None and df.height > 0:
        # Build chronological ~5-minute window summary points up to 12 points for crisp SVG chart
        windows = adapter.build_window_slices(df, window_seconds=300)
        # Pick representative slice around active fault / deviation if APR_18/JUL_15_16/JUN_05_08
        if len(windows) > 12:
            if ep_key in ("APR_18", "JUL_15_16"):
                start = min(max(0, len(windows) // 4), len(windows) - 12)
                sample_windows = windows[start : start + 12]
            else:
                sample_windows = windows[:12]
        else:
            sample_windows = windows

        history_series: List[Dict[str, Any]] = []
        latest_vals: Dict[str, float] = {}
        latest_context = "LOADED"
        wait_flags: List[str] = []
        latest_cycle = 1
        latest_ts = None

        baseline_nominal = {"TP2": 9.12, "TP3": 9.05, "Oil_temperature": 56.2, "Motor_current": 6.02, "DV_pressure": -0.02}
        for w_idx, ev_dt, w_df in sample_windows:
            last_row = w_df.row(-1, named=True)
            vals = {
                ch: round(float(last_row[ch]), 3)
                for ch in ("TP2", "TP3", "DV_pressure", "Reservoirs", "Oil_temperature", "Motor_current", "COMP", "LPS", "Oil_level", "DV_eletric")
                if ch in last_row and last_row[ch] is not None
            }
            ctx = classify_operating_context(vals, profile_id=profile.profile_id)
            history_series.append({
                "cycle": w_idx,
                "timestamp": ev_dt.isoformat(),
                "operating_context": ctx.operating_context,
                "values": vals,
            })
            latest_vals = vals
            latest_context = ctx.operating_context
            wait_flags = ctx.wait_restrictions
            latest_cycle = w_idx
            latest_ts = ev_dt.isoformat()

        def _delta_pct(ch: str, v: float) -> float:
            b = baseline_nominal.get(ch)
            if not b:
                return 0.0
            return round(((v - b) / abs(b)) * 100.0, 1)

        out_channels = [
            {
                "channel": ch,
                "value": latest_vals[ch],
                "unit": next((c.unit for c in profile.channels if c.channel == ch), ""),
                "delta_pct": _delta_pct(ch, latest_vals[ch]),
            }
            for ch in ("TP2", "TP3", "Oil_temperature", "Motor_current", "DV_pressure", "COMP", "LPS", "Oil_level")
            if ch in latest_vals
        ]
        result_payload = {
            "asset_id": asset_id,
            "profile_id": profile.profile_id,
            "episode_id": ep_key,
            "operating_context": latest_context,
            "wait_restrictions": wait_flags,
            "cycle": latest_cycle,
            "timestamp": latest_ts,
            "provenance_group": "APU_PLC_GATEWAY",
            "source_count": 1,
            "source_backed_by": f"uci-metropt3:{ep_key}",
            "chart_channels": profile.chart_primary_channels,
            "channels": out_channels,
            "history_series": history_series,
        }
        with _METROPT_CACHE_LOCK:
            _METROPT_TELEMETRY_CACHE[cache_key] = copy.deepcopy(result_payload)
        return result_payload

    # Clean non-file fallback derived from APU-01 episode specs
    fallback_payload = {
        "asset_id": asset_id,
        "profile_id": "metropt3_air_compressor",
        "episode_id": ep_key,
        "operating_context": "LOADED",
        "wait_restrictions": [],
        "cycle": 4,
        "provenance_group": "APU_PLC_GATEWAY",
        "source_count": 1,
        "source_backed_by": "profile-default:metropt3",
        "chart_channels": ["TP2", "TP3", "Oil_temperature", "Motor_current"],
        "channels": [
            {"channel": "TP2", "value": 7.38, "unit": "bar", "delta_pct": -19.1},
            {"channel": "TP3", "value": 8.78, "unit": "bar", "delta_pct": -3.0},
            {"channel": "Oil_temperature", "value": 76.1, "unit": "degC", "delta_pct": 35.4},
            {"channel": "Motor_current", "value": 5.71, "unit": "A", "delta_pct": -5.1},
            {"channel": "DV_pressure", "value": 2.01, "unit": "bar", "delta_pct": 0.0},
        ],
        "history_series": [
            {"cycle": 1, "timestamp": "2020-04-18T00:05:00Z", "operating_context": "LOADED", "values": {"TP2": 8.92, "TP3": 8.85, "Oil_temperature": 71.2, "Motor_current": 5.82}},
            {"cycle": 2, "timestamp": "2020-04-18T00:10:00Z", "operating_context": "LOADED", "values": {"TP2": 8.45, "TP3": 8.82, "Oil_temperature": 73.5, "Motor_current": 5.78}},
            {"cycle": 3, "timestamp": "2020-04-18T00:15:00Z", "operating_context": "LOADED", "values": {"TP2": 7.82, "TP3": 8.80, "Oil_temperature": 74.9, "Motor_current": 5.75}},
            {"cycle": 4, "timestamp": "2020-04-18T00:20:00Z", "operating_context": "LOADED", "values": {"TP2": 7.38, "TP3": 8.78, "Oil_temperature": 76.1, "Motor_current": 5.71}},
        ],
    }
    with _METROPT_CACHE_LOCK:
        _METROPT_TELEMETRY_CACHE[cache_key] = copy.deepcopy(fallback_payload)
    return fallback_payload


@router.get("/assets/{asset_id}/telemetry")
def get_asset_telemetry(
    asset_id: str,
    episode: Optional[str] = Query(None, description="Optional MetroPT-3 episode filter"),
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    _assert_asset_access(current_user, asset_id, store)
    resolved_asset = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    matched_asset = next(
        (a for a in _list_assets_raw(store, None, True) if a.get("asset_id") in (asset_id, resolved_asset)),
        None,
    )
    asset_profile_id = str(
        (matched_asset or {}).get("profile_id")
        or get_dataset_profile_service().get_profile_for_asset(resolved_asset).profile_id
    )
    scoped_episode = episode if asset_profile_id == "metropt3_air_compressor" else None

    if store.sb.connected:
        real_feed = store.sb.fetch_real_telemetry(resolved_asset, episode=scoped_episode)
        if real_feed:
            real_feed["expiry_status"] = compute_asset_expiry_status(
                pipeline, resolved_asset, sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER
            ).model_dump(mode="json")
            return real_feed

    if resolved_asset in store.custom_telemetry:
        data = dict(store.custom_telemetry[resolved_asset])
        data["expiry_status"] = compute_asset_expiry_status(
            pipeline, resolved_asset, sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER
        ).model_dump(mode="json")
        return data

    data = _metropt_episode_telemetry(resolved_asset, episode=scoped_episode or "APR_18")
    data["expiry_status"] = compute_asset_expiry_status(
        pipeline, resolved_asset, sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER
    ).model_dump(mode="json")
    return data


@router.get("/operations/expiry-status", response_model=ExpiryStatusResponse)
def get_operations_expiry_status(
    asset_id: str = Query("APU-TRN-01"),
    trigger_sweep: bool = Query(False, description="Optionally execute one idempotent append-only sweep check"),
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(get_current_user),
) -> ExpiryStatusResponse:
    _assert_asset_access(current_user, asset_id, store)
    if trigger_sweep:
        if current_user.role not in {"admin", "operator"}:
            raise HTTPException(status_code=403, detail="Only administrators or operators may trigger expiry sweeps.")
        sweep_expired_decisions_once(pipeline)
    return compute_asset_expiry_status(
        pipeline=pipeline,
        asset_id=asset_id,
        ttl_seconds=900,
        sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER,
    )


@router.get("/insurers")
def list_insurers(
    store: WorkspaceStore = Depends(get_workspace_store),
    _user: AuthUser = Depends(require_roles("admin", "yard")),
) -> List[Dict[str, Any]]:
    db_ins = store.sb.fetch_insurers()
    if store.sb.connected and db_ins is not None:
        store.insurers = db_ins
        return db_ins
    return store.insurers


@router.get("/insurers/accounts")
def list_insurer_accounts(
    store: WorkspaceStore = Depends(get_workspace_store),
    _user: AuthUser = Depends(require_roles("admin", "yard")),
) -> List[Dict[str, Any]]:
    """Read-only list of active Insurer user accounts so Rental Tenant Managers can assign claims."""
    users = _list_users_raw(store)
    return [
        {
            "email": str(u["email"]),
            "name": str(u.get("name") or u["email"]),
            "insurer_org_id": str(u.get("insurer_org_id") or u.get("tenant_id") or "INS-METRO-01"),
            "status": str(u.get("status") or "ACTIVE"),
        }
        for u in users
        if str(u.get("role") or "").lower() == "insurer"
        and str(u.get("status") or "ACTIVE").upper() in {"ACTIVE", "PENDING"}
    ]


@router.post("/insurers")
def create_insurer(
    req: InsurerOrgCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    org_id = (req.insurer_org_id or f"INS-{uuid4().hex[:6].upper()}").strip().upper()
    row = {
        "insurer_org_id": org_id,
        "name": req.name.strip(),
        "industry": req.industry.strip() or "Equipment Insurance",
        "status": req.status.strip().upper() or "ACTIVE",
    }
    store.insurers = [i for i in store.insurers if i["insurer_org_id"] != org_id] + [row]
    store.sb.upsert_insurer(org_id, row["name"], row["industry"], row["status"])
    return row


def _is_yard_visible_user(u: Dict[str, Any], yard_tenant_id: str) -> bool:
    u_scope = str(u.get("user_scope") or ("PLATFORM_INTERNAL" if str(u.get("role")).lower() == "admin" else "TENANT_SCOPED"))
    u_role = str(u.get("role") or "").lower()
    if u_scope == "PLATFORM_INTERNAL" or u_role != "operator":
        return False
    u_tenant = str(u.get("tenant_id") or "").strip()
    return bool(u_tenant) and u_tenant == yard_tenant_id


@router.get("/users")
def list_users(
    scope: Optional[str] = Query(None, description="Optional filter: tenant | insurer | platform"),
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> List[Dict[str, Any]]:
    all_users = _list_users_raw(store)
    out: List[Dict[str, Any]] = []
    for u in all_users:
        if str(u.get("email") or "").strip().lower() in _HIDDEN_INTERNAL_ADMIN_EMAILS:
            continue
        u_scope = str(u.get("user_scope") or ("PLATFORM_INTERNAL" if str(u.get("role")).lower() == "admin" else "TENANT_SCOPED"))
        u_role = str(u.get("role") or "").lower()
        # Inspector role commented out until client requests it
        if u_role == "inspector":
            continue
        if current_user.role != "admin":
            if not _is_yard_visible_user(u, current_user.tenant_id):
                continue
        if scope == "platform":
            if current_user.role != "admin" or u_scope != "PLATFORM_INTERNAL":
                continue
        elif scope == "insurer":
            if u_role != "insurer":
                continue
        elif scope == "tenant":
            if u_scope == "PLATFORM_INTERNAL" or u_role == "insurer":
                continue
        out.append(u)
    return out


@router.post("/users")
def create_user(
    req: UserCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, Any]:
    norm_role = req.role.strip().lower()
    if norm_role == "inspector":
        raise HTTPException(status_code=403, detail="Inspector role is currently disabled.")
    if current_user.role == "admin" and norm_role == "operator":
        raise HTTPException(
            status_code=403,
            detail="Platform Admins only manage Tenant Fleet Managers and Insurer accounts; Operators are managed by their Tenant Fleet Manager.",
        )
    if current_user.role == "yard" and norm_role != "operator":
        raise HTTPException(status_code=403, detail="Fleet Managers can only add Control Room Operator accounts.")
    users = _list_users_raw(store)
    norm_email = req.email.strip().lower()
    if any(str(existing.get("email") or "").strip().lower() == norm_email for existing in users):
        raise HTTPException(
            status_code=409,
            detail=f"An account for '{norm_email}' already exists.",
        )
    new_id = max((u["id"] for u in users), default=0) + 1
    user_scope = "PLATFORM_INTERNAL" if norm_role == "admin" else "TENANT_SCOPED"
    u = {
        "id": new_id,
        "name": req.name.strip(),
        "email": norm_email,
        "role": req.role.strip(),
        "scope": current_user.tenant_id if current_user.role == "yard" else req.scope.strip(),
        "tenant_id": current_user.tenant_id if current_user.role == "yard" else ("lotew_platform" if user_scope == "PLATFORM_INTERNAL" else req.scope.strip()),
        "user_scope": user_scope,
        "status": "Active",
        "active": "Just now",
    }
    store.users.append(u)
    store.sb.upsert_user(new_id, u["name"], u["email"], u["role"], u["scope"], "Active", user_scope=user_scope)
    return u


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    req: UserUpdate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, Any]:
    users = _list_users_raw(store)
    all_tenants = _list_tenants_raw(store)
    for u in users:
        if u["id"] == user_id:
            from ...services.auth_service import get_auth_service

            auth_svc = get_auth_service()
            existing_role = str(u.get("role", "")).lower()
            existing_status = str(u.get("status", "ACTIVE")).upper()
            target_email = str(u.get("email", "")).strip().lower()
            if existing_role == "inspector":
                raise HTTPException(status_code=403, detail="Inspector role is currently disabled.")
            if current_user.role != "admin" and not _is_yard_visible_user(u, current_user.tenant_id):
                raise HTTPException(status_code=403, detail="Cannot modify platform, manager, insurer, or cross-tenant accounts.")
            if target_email == current_user.email.lower():
                if req.role is not None and req.role.strip().lower() != existing_role:
                    raise HTTPException(status_code=400, detail="Cannot change your own active administrator role.")
                if req.status is not None and req.status.strip().upper() in {"SUSPENDED", "DISABLED", "INACTIVE", "DEACTIVATED"}:
                    raise HTTPException(status_code=400, detail="Cannot suspend or deactivate your own active account.")
            auth_rec = auth_svc._find_user(target_email)
            has_password = bool(auth_rec and auth_rec.get("password_hash"))
            if existing_status == "PENDING" and req.status is not None:
                requested_status = req.status.strip().upper()
                if requested_status == "ACTIVE" and not has_password:
                    raise HTTPException(
                        status_code=400,
                        detail="Pending users must set a password via their invitation link before becoming ACTIVE.",
                    )
            if req.role is not None:
                req_role = req.role.strip().lower()
                if req_role == "inspector":
                    raise HTTPException(status_code=403, detail="Inspector role is currently disabled.")
                if current_user.role != "admin" and req_role != existing_role:
                    raise HTTPException(status_code=403, detail="Fleet Managers cannot promote or change user roles.")
                u["role"] = req_role
            if req.scope is not None:
                req_scope = req.scope.strip()
                allowed_scopes = {current_user.tenant_id}
                if current_user.role != "admin" and req_scope not in allowed_scopes:
                    raise HTTPException(status_code=403, detail="Fleet Managers cannot reassign users across tenants.")
                u["scope"] = req_scope
            if req.status is not None:
                u["status"] = req.status.strip().upper()

            role_clean = str(u.get("role", "")).strip().lower()
            scope_clean = str(u.get("scope", "")).strip()
            insurer_org_id: Optional[str] = None
            if role_clean == "admin":
                user_scope = "PLATFORM_INTERNAL"
                u["scope"] = "All Tenants"
                u["tenant_id"] = "lotew_platform"
            elif role_clean == "insurer":
                user_scope = "TENANT_SCOPED"
                insurer_org_id = scope_clean if scope_clean.upper().startswith("INS-") else (u.get("insurer_org_id") or "INS-METRO-01")
                u["scope"] = insurer_org_id
                cur_tid = str(u.get("tenant_id") or "")
                u["tenant_id"] = cur_tid if cur_tid and not cur_tid.upper().startswith("INS-") else insurer_org_id
            else:
                user_scope = "TENANT_SCOPED"
                matched_tenant = next(
                    (
                        t
                        for t in all_tenants
                        if (t.get("id") == scope_clean or t.get("name") == scope_clean)
                        and _is_customer_tenant(t, include_deferred=True)
                    ),
                    None,
                )
                if matched_tenant:
                    resolved_tid = str(matched_tenant["id"])
                elif (
                    scope_clean.lower() == "all tenants"
                    or scope_clean == "lotew_platform"
                    or scope_clean.upper().startswith("INS-")
                    or not scope_clean
                ):
                    cur_tid = str(u.get("tenant_id") or "")
                    resolved_tid = (
                        cur_tid
                        if cur_tid and cur_tid != "lotew_platform" and not cur_tid.upper().startswith("INS-")
                        else "metro_porto"
                    )
                else:
                    resolved_tid = scope_clean
                u["scope"] = resolved_tid
                u["tenant_id"] = resolved_tid
            u["user_scope"] = user_scope
            u["insurer_org_id"] = insurer_org_id

            store.sb.upsert_user(
                u["id"],
                u["name"],
                u["email"],
                u["role"],
                u["scope"],
                u["status"],
                user_scope=user_scope,
                insurer_org_id=insurer_org_id,
            )
            final_status = str(u["status"]).upper()
            mem_rec = auth_svc._users.get(target_email)
            if mem_rec is not None:
                mem_rec["status"] = final_status
                mem_rec["role"] = u["role"]
                mem_rec["tenant_id"] = u["tenant_id"]
                mem_rec["user_scope"] = user_scope
                mem_rec["insurer_org_id"] = insurer_org_id
            for inv in auth_svc._invites_by_hash.values():
                if str(inv.get("email", "")).strip().lower() == target_email and str(inv.get("status")) == "PENDING":
                    if final_status in {"SUSPENDED", "DISABLED", "REVOKED", "DEACTIVATED"}:
                        inv["status"] = "REVOKED"
                    else:
                        inv["role"] = u["role"]
                        inv["tenant_id"] = u["tenant_id"]
                        inv["user_scope"] = user_scope
                        inv["insurer_org_id"] = insurer_org_id
            if final_status in {"SUSPENDED", "DISABLED", "REVOKED", "DEACTIVATED"}:
                store.sb.revoke_pending_invites_by_email(target_email)
            elif final_status == "PENDING":
                store.sb.sync_pending_invite_for_email(
                    target_email,
                    role=u["role"],
                    tenant_id=u["tenant_id"],
                    user_scope=user_scope,
                    insurer_org_id=insurer_org_id,
                )
            return u
    raise HTTPException(status_code=404, detail="User not found")


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, str]:
    users = _list_users_raw(store)
    for u in users:
        if u["id"] == user_id:
            existing_role = str(u.get("role", "")).lower()
            if str(u.get("email", "")).lower() == current_user.email.lower():
                raise HTTPException(status_code=400, detail="Cannot delete your own active account.")
            if existing_role == "inspector":
                raise HTTPException(status_code=403, detail="Inspector role is currently disabled.")
            if current_user.role != "admin" and not _is_yard_visible_user(u, current_user.tenant_id):
                raise HTTPException(status_code=403, detail="Cannot delete platform, manager, insurer, or cross-tenant accounts.")
            if u["email"] == "admin@lotew.io":
                raise HTTPException(status_code=400, detail="Cannot delete primary Platform Administrator")
            from ...services.auth_service import get_auth_service

            auth_svc = get_auth_service()
            norm_del_email = str(u["email"]).strip().lower()
            auth_svc.revoke_pending_invites(norm_del_email)
            auth_svc.revoke_user_sessions(norm_del_email)
            for aid in list(store.operator_asset_assignments.keys()):
                store.operator_asset_assignments[aid] = [
                    e for e in store.operator_asset_assignments[aid]
                    if e.strip().lower() != norm_del_email
                ]
            store.sb.remove_operator_assignments_by_email(norm_del_email)
            store.sb.delete_user_by_email(norm_del_email)
            store.users = [x for x in users if x["id"] != user_id]
            return {"status": "DELETED"}
    raise HTTPException(status_code=404, detail="User not found")


@router.get("/claims")
def list_claims(
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    claims = _list_claims_raw(store)
    if current_user.role == "insurer":
        return [c for c in claims if _insurer_can_access_claim(c, current_user)]
    if current_user.role == "operator":
        allowed_assets = _allowed_asset_ids_for_operator(current_user, store)
        return [
            c for c in claims
            if (c.get("tenant_id") or "metro_porto") == current_user.tenant_id
            and str(c.get("asset_id") or "") in allowed_assets
        ]
    if current_user.role != "admin":
        return [c for c in claims if (c.get("tenant_id") or "metro_porto") == current_user.tenant_id]
    return claims


@router.post("/claims")
def create_claim(
    req: ClaimCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    current_user: AuthUser = Depends(require_roles("admin", "yard")),
) -> Dict[str, Any]:
    raw_start = (req.incident_start_time or "").strip() or "2020-04-18T00:00:00Z"
    raw_end = (req.incident_end_time or "").strip() or "2020-04-18T23:59:59Z"
    start_dt = _parse_iso_dt(raw_start)
    end_dt = _parse_iso_dt(raw_end)
    if not start_dt or not end_dt:
        raise HTTPException(
            status_code=400,
            detail="Invalid ISO-8601 Incident Start (UTC) or Incident End (UTC) timestamp.",
        )
    max_allowed = datetime.now(timezone.utc) + timedelta(minutes=1)
    if start_dt > max_allowed or end_dt > max_allowed:
        raise HTTPException(
            status_code=400,
            detail="Incident Start (UTC) and Incident End (UTC) cannot be in the future.",
        )
    if end_dt < start_dt:
        raise HTTPException(
            status_code=400,
            detail="Incident End (UTC) cannot be earlier than Incident Start (UTC).",
        )

    requested_asset_id = req.asset_id.strip()
    resolved_asset_id = "APU-TRN-01" if requested_asset_id == "APU-01" else requested_asset_id
    all_assets = _list_assets_raw(store, None, True)
    matched_asset = next(
        (a for a in all_assets if a.get("asset_id") in (requested_asset_id, resolved_asset_id)),
        None,
    )
    if not matched_asset:
        raise HTTPException(status_code=404, detail=f"Asset '{requested_asset_id}' not found.")
    asset_tenant_id = str(matched_asset.get("tenant_id") or "metro_porto")
    if current_user.role == "yard" and asset_tenant_id != current_user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail=f"Cross-tenant access denied: asset '{requested_asset_id}' belongs to another tenant.",
        )

    current = _list_claims_raw(store)
    ins_id = (req.assigned_insurer_id or "INS-METRO-01").strip()
    ins_name = req.assigned_insurer_name
    if not ins_name:
        for ins in (store.sb.fetch_insurers() or store.insurers):
            if ins["insurer_org_id"] == ins_id:
                ins_name = ins["name"]
                break
    c = {
        "claim_id": f"CLM-APU-{len(current) + 1}-{uuid4().hex[:4].upper()}",
        "tenant_id": asset_tenant_id,
        "asset_id": str(matched_asset["asset_id"]),
        "rental_party": req.rental_party.strip(),
        "component": req.component_name.strip(),
        "amount_demo_usd": req.amount_demo_usd,
        "status": "Submitted · under insurer review",
        "incident_start_time": start_dt.isoformat(),
        "incident_end_time": end_dt.isoformat(),
        "lead_in_hours": req.lead_in_hours,
        "assigned_insurer_id": ins_id,
        "assigned_insurer_name": ins_name or ins_id,
        "assigned_reviewer_email": (req.assigned_reviewer_email or "").strip().lower() or None,
        "baseline_id": req.baseline_id or "BL-APU01-v1",
        "replay_scope": req.replay_scope or "CLAIM_WINDOW_ONLY",
    }
    store.claims.insert(0, c)
    store.sb.insert_claim(
        claim_id=c["claim_id"],
        tenant_id=c["tenant_id"],
        asset_id=c["asset_id"],
        rental_party=c["rental_party"],
        component_name=c["component"],
        amount_demo_usd=c["amount_demo_usd"],
        status=c["status"],
        incident_start_time=c["incident_start_time"],
        incident_end_time=c["incident_end_time"],
        lead_in_hours=c["lead_in_hours"],
        assigned_insurer_id=c["assigned_insurer_id"],
        assigned_insurer_name=c["assigned_insurer_name"],
        assigned_reviewer_email=c["assigned_reviewer_email"],
        baseline_id=c["baseline_id"],
        replay_scope=c["replay_scope"],
    )
    return c


@router.post("/authority/standards")
def create_action_standard(
    req: ActionStandardCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
    _user: AuthUser = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    item = {
        "standard_id": req.standard_id.strip(),
        "version": req.version.strip(),
        "proposed_action": req.proposed_action.strip(),
        "profile_id": req.profile_id.strip(),
        "required_channels": req.required_channels,
        "freshness_max_cycles": req.freshness_max_cycles,
        "freshness_ttl_seconds": req.freshness_ttl_seconds,
        "requires_independent_inspection": req.requires_independent_inspection,
        "requires_verified_baseline": req.requires_verified_baseline,
        "rule_source": req.rule_source.strip(),
    }
    store.custom_standards[item["standard_id"]] = item
    store.sb.upsert_action_standard(item)
    return item


class ClaimReplayEvalRequest(BaseModel):
    claim_id: str
    cutoff_time: str
    proposed_action: str = "CONTINUE_OPERATION"


def _parse_iso_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    s = str(val).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _claim_episode_key(claim: Dict[str, Any]) -> Optional[str]:
    start_s = str(claim.get("incident_start_time") or "")
    cid = str(claim.get("claim_id") or "")
    if "2020-02" in start_s or "2020-02" in cid:
        return "FEB_HEALTHY"
    if "2020-04" in start_s or "2020-04" in cid:
        return "APR_18"
    if "2020-06" in start_s or "2020-06" in cid:
        return "JUN_05_08"
    if "2020-07" in start_s or "2020-07" in cid or "2020-05" in start_s or "2020-05" in cid:
        return "JUL_15_16"
    return None


def _resolve_claim_window(claim: Dict[str, Any]) -> Dict[str, Any]:
    scope = str(claim.get("replay_scope") or "CLAIM_WINDOW_ONLY")
    start_dt = _parse_iso_dt(claim.get("incident_start_time"))
    end_dt = _parse_iso_dt(claim.get("incident_end_time"))
    lead_h = int(claim.get("lead_in_hours") or 24)
    effective_start = (start_dt - timedelta(hours=lead_h)) if (start_dt and scope == "CLAIM_WINDOW_ONLY") else start_dt
    return {
        "replay_scope": scope,
        "incident_start_time": start_dt.isoformat() if start_dt else None,
        "incident_end_time": end_dt.isoformat() if end_dt else None,
        "lead_in_hours": lead_h,
        "window_start": effective_start.isoformat() if effective_start else None,
        "window_end": end_dt.isoformat() if end_dt else None,
    }


@router.get("/claims/{claim_id}/timeline")
def get_claim_timeline(
    claim_id: str,
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    claims = _list_claims_raw(store)
    claim = next((c for c in claims if c.get("claim_id") == claim_id), None)
    if not claim and store.sb.connected:
        store.sb._cache_invalidate("claims")
        claims = _list_claims_raw(store)
        claim = next((c for c in claims if c.get("claim_id") == claim_id), None)
    if not claim:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_id}' not found.")
    if current_user.role == "insurer" and not _insurer_can_access_claim(claim, current_user):
        raise HTTPException(status_code=403, detail="Access denied: claim belongs to a different insurer organization.")
    if current_user.role == "operator":
        if (claim.get("tenant_id") or "metro_porto") != current_user.tenant_id or str(claim.get("asset_id") or "") not in _allowed_asset_ids_for_operator(current_user, store):
            raise HTTPException(status_code=403, detail="Access denied: claim asset is not assigned to your operator account.")
    elif current_user.role not in {"admin", "insurer"} and (claim.get("tenant_id") or "metro_porto") != current_user.tenant_id:
        raise HTTPException(status_code=403, detail=f"Cross-tenant access denied for claim '{claim_id}'.")

    win = _resolve_claim_window(claim)
    asset_id = str(claim.get("asset_id") or "APU-TRN-01")
    ep_key = _claim_episode_key(claim)

    frames: List[Dict[str, Any]] = []
    if store.sb.connected:
        db_rows = store.sb.fetch_evidence_streams_in_window(
            asset_id=asset_id,
            start_iso=win["window_start"] if win["replay_scope"] == "CLAIM_WINDOW_ONLY" else None,
            end_iso=win["window_end"] if win["replay_scope"] == "CLAIM_WINDOW_ONLY" else None,
            limit=180,
        ) or []
        for idx, r in enumerate(db_rows, start=1):
            canon = r.get("canonical_data") if isinstance(r.get("canonical_data"), dict) else {}
            comps = ((canon.get("measurements") or {}).get("components")) or {}
            values: Dict[str, Any] = {}
            for comp_vals in comps.values():
                if isinstance(comp_vals, dict):
                    for ch_k, ch_obj in comp_vals.items():
                        if isinstance(ch_obj, dict) and ch_obj.get("latest") is not None:
                            values[ch_k] = ch_obj["latest"]
            frames.append({
                "cycle": r.get("cycle_id") or idx,
                "timestamp": r.get("event_time") or r.get("available_time"),
                "operating_context": canon.get("operating_context") or "LOADED",
                "values": values,
                "source": "supabase_evidence_streams",
            })

    if not frames and ep_key is not None and asset_id in ("APU-TRN-01", "APU-01"):
        ep_data = _metropt_episode_telemetry(asset_id, episode=ep_key)
        frames = [
            {**pt, "source": ep_data.get("source_backed_by", f"uci-metropt3:{ep_key}")}
            for pt in (ep_data.get("history_series") or [])
        ]

    start_dt = _parse_iso_dt(win["window_start"])
    end_dt = _parse_iso_dt(win["window_end"])
    decisions: List[Dict[str, Any]] = []
    for rec in pipeline.sealed_records.values():
        if rec.asset_id != asset_id:
            continue
        rec_ts = rec.evaluated_at if rec.evaluated_at.tzinfo else rec.evaluated_at.replace(tzinfo=timezone.utc)
        if win["replay_scope"] == "CLAIM_WINDOW_ONLY" and start_dt and end_dt:
            if not (start_dt <= rec_ts <= end_dt):
                continue
        decisions.append(rec.model_dump(mode="json"))

    return {
        "claim": claim,
        "episode_key": ep_key,
        "allowed_window": win,
        "frames": frames,
        "decisions": decisions,
    }


@router.post("/replay/evaluate-claim")
def evaluate_claim_scoped_replay(
    req: ClaimReplayEvalRequest,
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "insurer")),
) -> Dict[str, Any]:
    from ...models.authority import ActionEvaluationRequest, CausalObservationInput, ChannelReading, ProposedActionType
    from ...services.authority_engine import AuthorityEngine

    claims = _list_claims_raw(store)
    claim = next((c for c in claims if c.get("claim_id") == req.claim_id), None)
    if not claim and store.sb.connected:
        store.sb._cache_invalidate("claims")
        claims = _list_claims_raw(store)
        claim = next((c for c in claims if c.get("claim_id") == req.claim_id), None)
    if not claim:
        raise HTTPException(status_code=404, detail=f"Claim '{req.claim_id}' not found.")
    if current_user.role == "insurer" and not _insurer_can_access_claim(claim, current_user):
        raise HTTPException(status_code=403, detail="Access denied: claim belongs to a different insurer organization.")
    if current_user.role not in {"admin", "insurer"} and (claim.get("tenant_id") or "metro_porto") != current_user.tenant_id:
        raise HTTPException(status_code=403, detail=f"Cross-tenant access denied for claim '{req.claim_id}'.")

    cutoff_dt = _parse_iso_dt(req.cutoff_time)
    if not cutoff_dt:
        raise HTTPException(status_code=400, detail="Invalid ISO-8601 cutoff_time.")

    win = _resolve_claim_window(claim)
    if current_user.role == "insurer" and win["replay_scope"] == "CLAIM_WINDOW_ONLY":
        start_dt = _parse_iso_dt(win["window_start"])
        end_dt = _parse_iso_dt(win["window_end"])
        if start_dt and end_dt and not (start_dt <= cutoff_dt <= end_dt):
            raise HTTPException(
                status_code=400,
                detail=f"Cutoff timestamp {cutoff_dt.isoformat()} is outside allowed claim window ({win['window_start']} to {win['window_end']}).",
            )

    timeline = get_claim_timeline(req.claim_id, store=store, pipeline=pipeline, current_user=current_user)
    asset_id = str(claim.get("asset_id") or "APU-TRN-01")
    tenant_id = str(claim.get("tenant_id") or "metro_porto")

    observations: List[CausalObservationInput] = []
    for f in timeline["frames"]:
        f_dt = _parse_iso_dt(f.get("timestamp"))
        if not f_dt or f_dt > cutoff_dt:
            continue
        vals = f.get("values") or {}
        ch_list = [
            ChannelReading(
                channel=k,
                value=float(v),
                unit="",
                provenance_group="APU_PLC_GATEWAY",
            )
            for k, v in vals.items()
            if isinstance(v, (int, float))
        ]
        observations.append(
            CausalObservationInput(
                tenant_id=tenant_id,
                asset_id=asset_id,
                profile_id="metropt3_air_compressor",
                operating_context=str(f.get("operating_context") or "LOADED"),
                cycle_id=int(f.get("cycle") or 1),
                documented_time=f_dt,
                event_time=f_dt,
                ingestion_time=f_dt + timedelta(seconds=2),
                available_time=f_dt + timedelta(seconds=5),
                channels=ch_list,
            )
        )

    try:
        prop_act = ProposedActionType(req.proposed_action)
    except ValueError:
        prop_act = ProposedActionType.CONTINUE_OPERATION

    baseline_key = str(claim.get("baseline_id") or "BL-APU01-v1")
    baseline = pipeline.baselines.get(baseline_key) or pipeline.baselines.get("BL-APU01-v1")
    engine = AuthorityEngine()
    decision = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id=tenant_id,
            asset_id=asset_id,
            profile_id="metropt3_air_compressor",
            proposed_action=prop_act,
            cutoff_time=cutoff_dt + timedelta(seconds=10),
            cutoff_cycle=observations[-1].cycle_id if observations else 0,
            observations=observations,
            baseline=baseline,
        )
    )
    return {
        "claim_id": req.claim_id,
        "cutoff_time": cutoff_dt.isoformat(),
        "causal_observations_used": len(observations),
        "allowed_window": win,
        "decision": decision.model_dump(mode="json"),
    }


@router.get("/records")
def list_records(
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    recs = list(pipeline.sealed_records.values())
    if current_user.role == "admin":
        return [r.model_dump(mode="json") for r in recs]
    if current_user.role == "insurer":
        allowed = _allowed_asset_ids_for_insurer(current_user, store)
        return [r.model_dump(mode="json") for r in recs if r.asset_id in allowed]
    if current_user.role == "operator":
        allowed = _allowed_asset_ids_for_operator(current_user, store)
        return [r.model_dump(mode="json") for r in recs if r.asset_id in allowed]
    return [r.model_dump(mode="json") for r in recs if r.tenant_id == current_user.tenant_id]


@router.get("/records/{record_id}")
def get_record(
    record_id: str,
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    if record_id not in pipeline.sealed_records:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found")
    rec = pipeline.sealed_records[record_id]
    if current_user.role != "admin":
        if current_user.role == "insurer":
            if rec.asset_id not in _allowed_asset_ids_for_insurer(current_user, store):
                raise HTTPException(status_code=403, detail="Access denied for this decision record.")
        elif current_user.role == "operator":
            if rec.asset_id not in _allowed_asset_ids_for_operator(current_user, store):
                raise HTTPException(status_code=403, detail="Access denied: asset not assigned to your operator account.")
        elif rec.tenant_id != current_user.tenant_id:
            raise HTTPException(status_code=403, detail="Cross-tenant access denied for this decision record.")
    return rec.model_dump(mode="json")


@router.get("/operations/decisions")
def list_operator_decisions(
    store: WorkspaceStore = Depends(get_workspace_store),
    replay: ReplayService = Depends(get_replay_service),
    current_user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    replay._hydrate_from_supabase()
    items = replay.live_operator_actions
    if current_user.role == "admin":
        return items
    allowed_assets = {a.get("asset_id") for a in _filter_assets_for_user(_list_assets_raw(store, None, True), current_user, store)}
    return [it for it in items if it.get("asset_id") in allowed_assets]


@router.get("/operations/history")
def list_operator_history(
    store: WorkspaceStore = Depends(get_workspace_store),
    replay: ReplayService = Depends(get_replay_service),
    current_user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    replay._hydrate_from_supabase()
    allowed_assets = (
        None
        if current_user.role == "admin"
        else {a.get("asset_id") for a in _filter_assets_for_user(_list_assets_raw(store, None, True), current_user, store)}
    )
    items: List[Dict[str, Any]] = []
    for act in replay.live_operator_actions:
        if allowed_assets is not None and act.get("asset_id") not in allowed_assets:
            continue
        items.insert(0, {
            "title": f"Operator decision recorded: {act['action']}",
            "detail": f"Asset {act['asset_id']} · execution_confirmed={act['execution_confirmed']}",
            "timestamp": act["recorded_at"],
        })
    if not items and (allowed_assets is None or "APU-TRN-01" in allowed_assets):
        items.extend([
            {"title": "Handover baseline BL-APU01-v1 recorded", "detail": "APU-TRN-01 · Feb 1, 2020 Healthy LOADED envelope", "timestamp": "2020-02-01T08:00:00Z"},
            {"title": "Apr 18 Air Leak & Oil Temp deviation detected", "detail": "APU-TRN-01 · LOADED TP2 7.38 bar, DV_pressure 2.01 bar, Oil_temperature 76.1 °C", "timestamp": "2020-04-18T00:30:00Z"},
            {"title": "Post-repair Baseline BL-APU01-v2 Stage-1 tracking", "detail": "APU-TRN-01 · Jun 8 recovery active clean LOADED windows", "timestamp": "2020-06-08T11:50:00Z"},
        ])
    return items
