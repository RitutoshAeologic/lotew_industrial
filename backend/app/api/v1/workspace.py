"""
Role-Based Workspace Domain Endpoints (Admin, Yard, Operator, Insurer).
Backed by Supabase (`platform.*`, `industrial.*`) with seamless offline in-memory fallback.
"""

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .replay import get_pipeline_service, get_replay_service
from ...services.industrial_pipeline import IndustrialPipelineService
from ...services.replay_service import ReplayService
from ...services.supabase_store import get_supabase_workspace_client

router = APIRouter(prefix="/api/v1/industrial", tags=["Workspace Management & Records"])


class TenantCreate(BaseModel):
    name: str
    industry: str = "Equipment rental"
    access: str = "Active"


class AssetCreate(BaseModel):
    asset_id: str
    tenant_name: str
    asset_type: str = "Excavator"
    components: List[str]


class BaselineCreate(BaseModel):
    cycle: int = 1665
    note: str = "Recorded handover measurements only; not independently verified as whole-machine health."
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


class ClaimCreate(BaseModel):
    asset_id: str
    rental_party: str = "Demo Contractor Ltd"
    component_name: str
    amount_demo_usd: float


class ActionStandardCreate(BaseModel):
    proposed_action: str
    standard_id: str
    version: str = "1.0.0"
    required_channels: List[str]
    freshness_max_cycles: int = 10
    freshness_ttl_seconds: int = 3600
    requires_independent_inspection: bool = False
    requires_verified_baseline: bool = False
    rule_source: str = "CLIENT_AGREED_STANDARD"


class WorkspaceStore:
    def __init__(self):
        self.sb = get_supabase_workspace_client()
        self.tenants: List[Dict[str, Any]] = [
            {"id": "TEN-001", "name": "Demo Rental Yard", "industry": "Equipment rental", "access": "Active"},
            {"id": "TEN-002", "name": "Demo Contractor Ltd", "industry": "Fleet operator", "access": "Active"},
            {"id": "TEN-003", "name": "Demo Insurer Co.", "industry": "Insurance", "access": "Read-only"},
            {"id": "TEN-004", "name": "Hydraulic Demo Lab", "industry": "Dataset sandbox", "access": "Sandbox"},
        ]
        self.users: List[Dict[str, Any]] = [
            {"id": 1, "name": "Lotew Super Admin", "email": "admin@lotew.io", "role": "Platform admin", "scope": "All tenants", "status": "Active", "active": "Active session"},
            {"id": 2, "name": "Rental Yard Manager", "email": "manager@yard.example.test", "role": "Asset owner", "scope": "Demo Rental Yard", "status": "Active", "active": "Active session"},
            {"id": 3, "name": "Fleet Operator", "email": "operator@contractor.example.test", "role": "Operator", "scope": "Demo Contractor Ltd", "status": "Active", "active": "Active session"},
            {"id": 4, "name": "Insurer Claims Adjuster", "email": "claims@insurer.example.test", "role": "Insurer read-only", "scope": "Demo Insurer Co.", "status": "Active", "active": "Active session"},
        ]
        self.assets: List[Dict[str, Any]] = [
            {"asset_id": "EX-204", "tenant": "Demo Rental Yard", "type": "Excavator", "components": ["Axial piston main pump", "Hydraulic circuit"], "status": "Active", "last": "Cycle 1811"},
            {"asset_id": "BOB-018", "tenant": "Demo Rental Yard", "type": "Skid-steer loader", "components": ["Hydraulic circuit"], "status": "Active", "last": "Cycle 1420"},
            {"asset_id": "EX-117", "tenant": "Demo Contractor Ltd", "type": "Excavator", "components": ["Main boom cylinder"], "status": "In operation", "last": "Cycle 1112"},
            {"asset_id": "LD-032", "tenant": "Demo Contractor Ltd", "type": "Wheel loader", "components": ["Transmission"], "status": "Inspection due", "last": "Cycle 1112"},
        ]
        self.baselines: Dict[str, Dict[str, Any]] = {
            "EX-204": {
                "asset_id": "EX-204",
                "cycle": 1665,
                "baseline_version": "BL-EX204-v1",
                "validity_status": "UNVERIFIED_STABILITY",
                "note": "Recorded handover measurements only; not independently verified as whole-machine health.",
                "channels": [
                    {"channel": "PS1", "value": 155.0, "unit": "bar", "band": "150.0-160.0 bar"},
                    {"channel": "PS2", "value": 123.5, "unit": "bar", "band": "120.0-130.0 bar"},
                    {"channel": "FS1", "value": 19.2, "unit": "L/min", "band": "18.5-20.0 L/min"},
                    {"channel": "TS1", "value": 34.0, "unit": "degC", "band": "30.0-40.0 degC"},
                    {"channel": "VS1", "value": 0.60, "unit": "mm/s", "band": "0.50-0.70 mm/s"},
                ],
            },
            "BOB-018": {
                "asset_id": "BOB-018",
                "cycle": 1420,
                "baseline_version": "BL-BOB018-v1",
                "validity_status": "UNVERIFIED_STABILITY",
                "note": "Recorded handover measurements only.",
                "channels": [
                    {"channel": "PS1", "value": 152.0, "unit": "bar", "band": "150.0-160.0 bar"},
                    {"channel": "FS1", "value": 18.9, "unit": "L/min", "band": "18.5-20.0 L/min"},
                    {"channel": "TS1", "value": 33.8, "unit": "degC", "band": "30.0-40.0 degC"},
                ],
            },
            "EX-117": {
                "asset_id": "EX-117",
                "cycle": 1100,
                "baseline_version": "BL-EX117-v1",
                "validity_status": "UNVERIFIED_STABILITY",
                "note": "Recorded handover measurements only.",
                "channels": [
                    {"channel": "PS1", "value": 154.5, "unit": "bar", "band": "150.0-160.0 bar"},
                    {"channel": "FS1", "value": 19.1, "unit": "L/min", "band": "18.5-20.0 L/min"},
                    {"channel": "TS1", "value": 33.5, "unit": "degC", "band": "30.0-40.0 degC"},
                ],
            },
        }
        self.claims: List[Dict[str, Any]] = [
            {"claim_id": "DEMO-CLM-204", "asset_id": "EX-204", "rental_party": "Demo Contractor Ltd", "component": "Axial piston main pump", "amount_demo_usd": 18500.0, "status": "Submitted · under insurer review"},
            {"claim_id": "DEMO-CLM-188", "asset_id": "BOB-018", "rental_party": "Demo Site Co.", "component": "Lift arm pin", "amount_demo_usd": 3200.0, "status": "Evidence requested"},
        ]
        self.custom_standards: Dict[str, Dict[str, Any]] = {}
        self._sync_initial_supabase_seed()

    def _sync_initial_supabase_seed(self) -> None:
        """Ensures core workspace tables in Supabase are seeded if initially empty, and loads live DB rows."""
        if not self.sb.connected:
            return
        db_tenants = self.sb.fetch_tenants() or []
        existing_ids = {t["id"] for t in db_tenants}
        for t in self.tenants:
            if t["id"] not in existing_ids:
                self.sb.insert_tenant(t["id"], t["name"], t["industry"], t["access"])

        db_users = self.sb.fetch_users()
        if db_users is not None and len(db_users) == 0:
            for u in self.users:
                self.sb.upsert_user(u["id"], u["name"], u["email"], u["role"], u["scope"], u["status"])

        db_assets = self.sb.fetch_assets() or []
        existing_asset_ids = {a["asset_id"] for a in db_assets}
        for a in self.assets:
            if a["asset_id"] not in existing_asset_ids:
                self.sb.upsert_asset(a["asset_id"], a["tenant"], a["type"], a["components"], a["status"])

        db_claims = self.sb.fetch_claims()
        if db_claims is not None and len(db_claims) == 0:
            for c in self.claims:
                self.sb.insert_claim(c["claim_id"], "TEN-001", c["asset_id"], c["rental_party"], c["component"], c["amount_demo_usd"], c["status"])


@lru_cache()
def get_workspace_store() -> WorkspaceStore:
    return WorkspaceStore()


@router.get("/admin/overview")
async def admin_overview(
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> Dict[str, Any]:
    tenants = await list_tenants(store)
    assets = await list_assets(None, store)
    users = await list_users(store)
    ev_stats = store.sb.count_evidence_streams() if store.sb.connected else None
    return {
        "tenants_count": len(tenants),
        "assets_count": len(assets),
        "users_count": len(users),
        "sealed_records_count": len(pipeline.sealed_records),
        "evidence_streams_count": ev_stats["total"] if ev_stats else 0,
        "supabase_connected": store.sb.connected,
        "is_simulated_demo": True,
    }


@router.get("/tenants")
async def list_tenants(store: WorkspaceStore = Depends(get_workspace_store)) -> List[Dict[str, Any]]:
    db_rows = store.sb.fetch_tenants()
    if db_rows:
        store.tenants = db_rows
        return db_rows
    return store.tenants


@router.post("/tenants")
async def create_tenant(req: TenantCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    current = await list_tenants(store)
    new_id = f"TEN-{len(current) + 1:03d}-{uuid4().hex[:4].upper()}"
    t = {"id": new_id, "name": req.name.strip(), "industry": req.industry.strip(), "access": req.access.strip()}
    store.tenants.append(t)
    store.sb.insert_tenant(t["id"], t["name"], t["industry"], t["access"])
    return t


@router.get("/datasets")
async def list_datasets(store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    ev_stats = store.sb.count_evidence_streams() if store.sb.connected else None
    count_label = f"{ev_stats['total']:,} synced rows" if ev_stats and ev_stats["total"] > 0 else "2,205 cycles"
    return {
        "pilot_enabled": "UCI Hydraulic Systems",
        "datasets": [
            {"name": "UCI Hydraulic Systems", "tenant": "Hydraulic Demo Lab", "format": "CSV / TXT / Parquet", "records": count_label, "status": "PILOT_ENABLED"},
            {"name": "MetroPT-3", "tenant": "Not enabled", "format": "CSV", "records": "—", "status": "DEFERRED"},
            {"name": "SCANIA Component X", "tenant": "Not enabled", "format": "CSV", "records": "—", "status": "DEFERRED"},
            {"name": "Petrobras 3W", "tenant": "Not enabled", "format": "Parquet", "records": "—", "status": "DEFERRED"},
        ],
    }


@router.get("/assets")
async def list_assets(
    tenant_name: Optional[str] = Query(None),
    store: WorkspaceStore = Depends(get_workspace_store),
) -> List[Dict[str, Any]]:
    db_assets = store.sb.fetch_assets()
    assets = db_assets if db_assets else store.assets
    if db_assets:
        store.assets = db_assets
    if tenant_name:
        return [a for a in assets if a["tenant"] == tenant_name]
    return assets


@router.post("/assets")
async def create_asset(req: AssetCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    a = {
        "asset_id": req.asset_id.strip(),
        "tenant": req.tenant_name.strip(),
        "type": req.asset_type.strip() or "Excavator",
        "components": [c.strip() for c in req.components if c.strip()] or ["Hydraulic circuit"],
        "status": "Active",
        "last": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
    store.assets.insert(0, a)
    store.sb.upsert_asset(a["asset_id"], a["tenant"], a["type"], a["components"], a["status"])
    # Create an initial handover baseline record in memory/Supabase so Yard Baseline view always resolves
    if a["asset_id"] not in store.baselines:
        default_channels = [
            {"channel": "PS1", "value": 154.0, "unit": "bar", "band": "150.0-160.0 bar"},
            {"channel": "FS1", "value": 19.0, "unit": "L/min", "band": "18.5-20.0 L/min"},
            {"channel": "TS1", "value": 34.2, "unit": "degC", "band": "30.0-40.0 degC"},
        ]
        tenant_id = store.sb.ensure_tenant(a["tenant"]) if store.sb.connected else "TEN-001"
        store.baselines[a["asset_id"]] = store.sb.upsert_baseline(
            tenant_id=tenant_id,
            asset_id=a["asset_id"],
            cycle=1000,
            channels=default_channels,
            note="Initial onboarding baseline captured; unverified until independent inspection.",
        )
    return a


@router.get("/assets/{asset_id}/baseline")
async def get_asset_baseline(asset_id: str, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    if store.sb.connected:
        db_bl = store.sb.fetch_baseline(asset_id)
        if db_bl:
            # Ensure EX-204 includes all 5 showcase channels consistently
            if asset_id == "EX-204" and len(db_bl.get("channels", [])) < 5 and asset_id in store.baselines:
                return store.baselines[asset_id]
            return db_bl
    if asset_id in store.baselines:
        return store.baselines[asset_id]
    # Check if asset exists dynamically and generate unverified handover snapshot
    assets = await list_assets(None, store)
    if any(a["asset_id"] == asset_id for a in assets):
        return {
            "asset_id": asset_id,
            "cycle": 1000,
            "baseline_version": f"BL-{asset_id}-v1",
            "validity_status": "UNVERIFIED_STABILITY",
            "note": "Initial asset baseline record; no whole-machine health certification implied.",
            "channels": [
                {"channel": "PS1", "value": 154.0, "unit": "bar", "band": "150.0-160.0 bar"},
                {"channel": "FS1", "value": 19.0, "unit": "L/min", "band": "18.5-20.0 L/min"},
                {"channel": "TS1", "value": 34.2, "unit": "degC", "band": "30.0-40.0 degC"},
            ],
        }
    raise HTTPException(status_code=404, detail=f"Baseline for {asset_id} not found")


@router.post("/assets/{asset_id}/baseline")
async def create_or_update_baseline(
    asset_id: str,
    req: BaselineCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
) -> Dict[str, Any]:
    channels = req.channels or [
        {"channel": "PS1", "value": 155.0, "unit": "bar", "band": "150.0-160.0 bar"},
        {"channel": "FS1", "value": 19.2, "unit": "L/min", "band": "18.5-20.0 L/min"},
        {"channel": "TS1", "value": 34.0, "unit": "degC", "band": "30.0-40.0 degC"},
    ]
    tenant_id = "TEN-001"
    if store.sb.connected:
        assets = await list_assets(None, store)
        matched = next((a for a in assets if a["asset_id"] == asset_id), None)
        if matched and matched.get("tenant_id"):
            tenant_id = str(matched["tenant_id"])
    bl = store.sb.upsert_baseline(tenant_id=tenant_id, asset_id=asset_id, cycle=req.cycle, channels=channels, note=req.note)
    store.baselines[asset_id] = bl
    return bl


@router.get("/assets/{asset_id}/telemetry")
async def get_asset_telemetry(asset_id: str, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    if store.sb.connected:
        real_feed = store.sb.fetch_real_telemetry(asset_id)
        if real_feed:
            return real_feed

    if asset_id == "EX-204":
        return {
            "asset_id": "EX-204",
            "cycle": 1811,
            "provenance_group": "PLC_GATEWAY_01",
            "source_count": 1,
            "channels": [
                {"channel": "PS1", "value": 145.0, "unit": "bar", "delta_pct": -6.5},
                {"channel": "FS1", "value": 17.5, "unit": "L/min", "delta_pct": -8.8},
                {"channel": "TS1", "value": 37.5, "unit": "degC", "delta_pct": 10.3},
                {"channel": "VS1", "value": 0.75, "unit": "mm/s", "delta_pct": 25.0},
            ],
            "history_series": [
                {"cycle": 1665, "ps1": 155.0, "fs1": 19.2, "ts1": 34.0},
                {"cycle": 1784, "ps1": 154.0, "fs1": 18.8, "ts1": 34.6},
                {"cycle": 1795, "ps1": None, "fs1": 18.6, "ts1": 35.8},
                {"cycle": 1811, "ps1": 145.0, "fs1": 17.5, "ts1": 37.5},
            ],
        }
    return {
        "asset_id": asset_id,
        "cycle": 1112,
        "provenance_group": "PLC_GATEWAY_03",
        "source_count": 1,
        "channels": [
            {"channel": "PS1", "value": 154.5, "unit": "bar", "delta_pct": 0.0},
            {"channel": "FS1", "value": 19.1, "unit": "L/min", "delta_pct": 0.0},
            {"channel": "TS1", "value": 33.8, "unit": "degC", "delta_pct": 0.6},
        ],
        "history_series": [
            {"cycle": 1100, "ps1": 154.5, "fs1": 19.1, "ts1": 33.5},
            {"cycle": 1106, "ps1": 154.6, "fs1": 19.1, "ts1": 33.7},
            {"cycle": 1112, "ps1": 154.5, "fs1": 19.1, "ts1": 33.8},
        ],
    }


@router.get("/users")
async def list_users(store: WorkspaceStore = Depends(get_workspace_store)) -> List[Dict[str, Any]]:
    db_users = store.sb.fetch_users()
    if db_users:
        store.users = db_users
        return db_users
    return store.users


@router.post("/users")
async def create_user(req: UserCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    users = await list_users(store)
    new_id = max((u["id"] for u in users), default=0) + 1
    u = {
        "id": new_id,
        "name": req.name.strip(),
        "email": req.email.strip(),
        "role": req.role.strip(),
        "scope": req.scope.strip(),
        "status": "Active",
        "active": "Just now",
    }
    store.users.append(u)
    store.sb.upsert_user(new_id, u["name"], u["email"], u["role"], u["scope"], "Active")
    return u


@router.patch("/users/{user_id}")
async def update_user(user_id: int, req: UserUpdate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    users = await list_users(store)
    for u in users:
        if u["id"] == user_id:
            if req.role is not None:
                u["role"] = req.role.strip()
            if req.scope is not None:
                u["scope"] = req.scope.strip()
            if req.status is not None:
                u["status"] = req.status.strip()
            store.sb.upsert_user(u["id"], u["name"], u["email"], u["role"], u["scope"], u["status"])
            return u
    raise HTTPException(status_code=404, detail="User not found")


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, str]:
    users = await list_users(store)
    for u in users:
        if u["id"] == user_id:
            if u["email"] == "admin@lotew.io":
                raise HTTPException(status_code=400, detail="Cannot delete primary Platform Administrator")
            store.sb.delete_user_by_email(u["email"])
            store.users = [x for x in users if x["id"] != user_id]
            return {"status": "DELETED"}
    raise HTTPException(status_code=404, detail="User not found")


@router.get("/claims")
async def list_claims(store: WorkspaceStore = Depends(get_workspace_store)) -> List[Dict[str, Any]]:
    db_claims = store.sb.fetch_claims()
    if db_claims:
        store.claims = db_claims
        return db_claims
    return store.claims


@router.post("/claims")
async def create_claim(req: ClaimCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    current = await list_claims(store)
    c = {
        "claim_id": f"CLM-{len(current) + 205}-{uuid4().hex[:4].upper()}",
        "asset_id": req.asset_id.strip(),
        "rental_party": req.rental_party.strip(),
        "component": req.component_name.strip(),
        "amount_demo_usd": req.amount_demo_usd,
        "status": "Submitted · under insurer review",
    }
    store.claims.insert(0, c)
    store.sb.insert_claim(
        claim_id=c["claim_id"],
        tenant_id="TEN-001",
        asset_id=c["asset_id"],
        rental_party=c["rental_party"],
        component_name=c["component"],
        amount_demo_usd=c["amount_demo_usd"],
        status=c["status"],
    )
    return c


@router.post("/authority/standards")
async def create_action_standard(req: ActionStandardCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    item = {
        "standard_id": req.standard_id.strip(),
        "version": req.version.strip(),
        "proposed_action": req.proposed_action.strip(),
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


@router.get("/records")
async def list_records(pipeline: IndustrialPipelineService = Depends(get_pipeline_service)) -> List[Dict[str, Any]]:
    return [r.model_dump(mode="json") for r in pipeline.sealed_records.values()]


@router.get("/records/{record_id}")
async def get_record(record_id: str, pipeline: IndustrialPipelineService = Depends(get_pipeline_service)) -> Dict[str, Any]:
    if record_id not in pipeline.sealed_records:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found")
    return pipeline.sealed_records[record_id].model_dump(mode="json")


@router.get("/operations/decisions")
async def list_operator_decisions(replay: ReplayService = Depends(get_replay_service)) -> List[Dict[str, Any]]:
    return replay.live_operator_actions


@router.get("/operations/history")
async def list_operator_history(replay: ReplayService = Depends(get_replay_service)) -> List[Dict[str, Any]]:
    items = [
        {"title": "Recorded handover measurements", "detail": "EX-204 · cycle 1665", "timestamp": "2024-01-01T09:00:00Z"},
        {"title": "Level 2 in-cab alarm delivered", "detail": "PS1 145.0 bar (-6.5%), FS1 -8.8%", "timestamp": "2024-01-01T11:26:00Z"},
    ]
    for act in replay.live_operator_actions:
        items.insert(0, {
            "title": f"Operator decision recorded: {act['action']}",
            "detail": f"Asset {act['asset_id']} · execution_confirmed={act['execution_confirmed']}",
            "timestamp": act["recorded_at"],
        })
    return items
