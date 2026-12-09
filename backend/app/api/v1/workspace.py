"""
Role-Based Workspace Domain Endpoints (Admin, Yard, Operator, Insurer).
Backed by Supabase (`platform.*`, `industrial.*`) and DatasetProfileService,
with authentic UCI MetroPT-3 telemetry extracts & seamless offline fallback.
"""

from datetime import datetime, timezone
from functools import lru_cache
import logging
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .replay import get_pipeline_service, get_replay_service
from ...adapters.metropt_adapter import METROPT_EPISODES, MetroPTAdapter
from ...core.config import get_settings
from ...models.replay import ExpiryStatusResponse, PostRepairSignoffRequest, PostRepairSignoffResponse
from ...services.dataset_profile_service import get_dataset_profile_service
from ...services.industrial_pipeline import IndustrialPipelineService
from ...services.operating_context import classify_operating_context
from ...services.replay_service import ReplayService
from ...services.supabase_store import get_supabase_workspace_client
from ...services.ttl_sweeper import compute_asset_expiry_status, sweep_expired_decisions_once

logger = logging.getLogger("lotew.industrial.api.workspace")
router = APIRouter(prefix="/api/v1/industrial", tags=["Workspace Management & Records"])


class TenantCreate(BaseModel):
    name: str
    industry: str = "Rail Pneumatic Fleet"
    access: str = "Active"


class AssetCreate(BaseModel):
    asset_id: str
    tenant_name: str
    asset_type: str = "Rotary Screw Air Compressor (APU)"
    profile_id: Optional[str] = None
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


class ClaimCreate(BaseModel):
    asset_id: str
    rental_party: str = "Metro do Porto — Line 3 Fleet"
    component_name: str
    amount_demo_usd: float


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


class WorkspaceStore:
    def __init__(self):
        self.sb = get_supabase_workspace_client()
        self.tenants: List[Dict[str, Any]] = [
            {"id": "metro_porto", "name": "Metro do Porto — Fleet Engineering", "industry": "Rail Pneumatic Fleet", "access": "Active"},
            {"id": "metro_ops", "name": "Metro Operations Control", "industry": "Transit Operations", "access": "Active"},
            {"id": "metro_insurer", "name": "Transit Equipment Insurer (Read-Only)", "industry": "Insurance", "access": "Read-only"},
            {"id": "hydraulic_lab", "name": "UCI Hydraulic Systems Test Rig", "industry": "Dataset benchmark (Deferred)", "access": "DEFERRED"},
        ]
        self.users: List[Dict[str, Any]] = [
            {"id": 1, "name": "Lotew Super Admin", "email": "admin@lotew.io", "role": "Platform admin", "scope": "All tenants", "status": "Active", "active": "Active session"},
            {"id": 2, "name": "Metro Fleet Engineer", "email": "fleet@metro-porto.example.test", "role": "Asset owner", "scope": "Metro do Porto — Fleet Engineering", "status": "Active", "active": "Active session"},
            {"id": 3, "name": "Control Room Operator", "email": "operator@metro-ops.example.test", "role": "Operator", "scope": "Metro Operations Control", "status": "Active", "active": "Active session"},
            {"id": 4, "name": "Equipment Underwriting Reviewer", "email": "claims@metro-insurer.example.test", "role": "Insurer read-only", "scope": "Transit Equipment Insurer (Read-Only)", "status": "Active", "active": "Active session"},
        ]
        self.assets: List[Dict[str, Any]] = [
            {
                "asset_id": "APU-TRN-01",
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
                "tenant": "Metro Operations Control",
                "type": "Rotary Screw Air Compressor (APU)",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "LOADED",
                "components": ["Air Compressor", "Dryer Valve DV", "LPS Switch"],
                "status": "In operation",
                "last": "May 29 Episode · Window #6",
            },
            {
                "asset_id": "APU-TRN-04",
                "tenant": "Metro Operations Control",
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
            {"claim_id": "CLM-APU01-2020-04", "asset_id": "APU-TRN-01", "rental_party": "Metro do Porto — Line 3 Fleet", "component": "Air Leak / Pneumatic Pressure Loss (Apr 18, 2020)", "amount_demo_usd": 14200.0, "status": "Under Claim Replay Review · Apr 18 Episode"},
            {"claim_id": "CLM-APU01-2020-05", "asset_id": "APU-TRN-01", "rental_party": "Metro do Porto — Line 3 Fleet", "component": "High Oil Temp & Air Leak Progression (May 29–30, 2020)", "amount_demo_usd": 22800.0, "status": "Evidence Audit · May 29–30 Episode"},
            {"claim_id": "CLM-APU01-2020-06", "asset_id": "APU-TRN-01", "rental_party": "Metro do Porto — Line 3 Fleet", "component": "Air Leak Repair & Post-Repair Restart (Jun 5–8, 2020)", "amount_demo_usd": 9600.0, "status": "Post-Repair Baseline v2 Verification"},
        ]
        self.custom_standards: Dict[str, Dict[str, Any]] = {}


@lru_cache()
def get_workspace_store() -> WorkspaceStore:
    return WorkspaceStore()


@router.get("/admin/overview")
async def admin_overview(
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> Dict[str, Any]:
    tenants = await list_tenants(store)
    assets = await list_assets(tenant_name=None, include_deferred=False, store=store)
    users = await list_users(store)
    ev_stats = store.sb.count_evidence_streams() if store.sb.connected else None
    active_prof = get_dataset_profile_service().get_active_profile()
    return {
        "tenants_count": len(tenants),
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
    prof_svc = get_dataset_profile_service()
    profiles = prof_svc.list_profiles(include_deferred=True)
    active = prof_svc.get_active_profile()
    ev_stats = store.sb.count_evidence_streams() if store.sb.connected else None
    ev_count = ev_stats["total"] if ev_stats else 0

    tenant_map = {
        "metropt3_air_compressor": "Metro do Porto — Fleet Engineering",
        "uci_hydraulic_test_bench": "Hydraulic Demo Lab",
        "scania_fleet": "SCANIA Commercial Fleet",
        "petrobras_3w": "Petrobras Offshore Operations",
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
    return {
        "pilot_enabled": active.display_name,
        "active_profile_id": active.profile_id,
        "active_profile": active.model_dump(mode="json"),
        "profiles": [p.model_dump(mode="json") for p in profiles],
        "episodes": list(METROPT_EPISODES.values()),
        "datasets": datasets_list,
    }


@router.post("/datasets/{profile_id}/activate")
async def activate_dataset_profile(profile_id: str) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    try:
        activated = prof_svc.activate_profile(profile_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    return {
        "status": "ACTIVATED",
        "active_profile_id": activated.profile_id,
        "active_profile": activated.model_dump(mode="json"),
    }


@router.get("/assets")
async def list_assets(
    tenant_name: Optional[str] = Query(None),
    include_deferred: bool = Query(False),
    store: WorkspaceStore = Depends(get_workspace_store),
) -> List[Dict[str, Any]]:
    db_assets = store.sb.fetch_assets()
    assets = db_assets if db_assets else store.assets
    if db_assets:
        store.assets = db_assets
    if not include_deferred:
        assets = [a for a in assets if str(a.get("status", "")).upper() != "DEFERRED" and a.get("asset_id") != "hydraulic_rig_01"]
    if tenant_name:
        return [a for a in assets if a["tenant"] == tenant_name]
    return assets


@router.post("/assets")
async def create_asset(req: AssetCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    prof_svc = get_dataset_profile_service()
    profile = prof_svc.get_profile(req.profile_id) if req.profile_id else prof_svc.get_active_profile()
    if profile is None:
        profile = prof_svc.get_active_profile()

    a = {
        "asset_id": req.asset_id.strip(),
        "tenant": req.tenant_name.strip(),
        "type": req.asset_type.strip() or profile.display_name,
        "profile_id": profile.profile_id,
        "operating_context": profile.operating_modes[0] if profile.operating_modes else "LOADED",
        "components": [c.strip() for c in req.components if c.strip()] or ["Air Compressor", "Dryer Towers"],
        "status": "Active",
        "last": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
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
        tenant_id = store.sb.ensure_tenant(a["tenant"]) if store.sb.connected else "metro_porto"
        store.baselines[a["asset_id"]] = store.sb.upsert_baseline(
            tenant_id=tenant_id,
            asset_id=a["asset_id"],
            cycle=1,
            channels=default_channels,
            note="Initial onboarding baseline captured; unverified until independent inspection.",
        )
    return a


@router.get("/assets/{asset_id}/baseline")
async def get_asset_baseline(
    asset_id: str,
    version: Optional[str] = Query(None, description="Optional baseline version e.g. v2 or BL-APU01-v2"),
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> Dict[str, Any]:
    resolved_asset_id = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    if version and ("v2" in version.lower()) and "BL-APU01-v2" in pipeline.baselines:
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
            "independently_verified": bl.independently_verified,
            "signoff_actor": bl.signoff_actor,
            "signoff_at": bl.signoff_at.isoformat() if bl.signoff_at else None,
            "note": bl.baseline_origin,
            "channels": store.baselines.get("APU-TRN-01", {}).get("channels", []),
        }

    if store.sb.connected:
        db_bl = store.sb.fetch_baseline(resolved_asset_id)
        if db_bl:
            return db_bl

    if resolved_asset_id in store.baselines:
        return store.baselines[resolved_asset_id]

    assets = await list_assets(None, True, store)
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
async def create_or_update_baseline(
    asset_id: str,
    req: BaselineCreate,
    store: WorkspaceStore = Depends(get_workspace_store),
) -> Dict[str, Any]:
    resolved_asset_id = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    channels = req.channels or store.baselines["APU-TRN-01"]["channels"]
    tenant_id = "metro_porto"
    if store.sb.connected:
        assets = await list_assets(None, True, store)
        matched = next((a for a in assets if a["asset_id"] in (asset_id, resolved_asset_id)), None)
        if matched and matched.get("tenant_id"):
            tenant_id = str(matched["tenant_id"])
    bl = store.sb.upsert_baseline(tenant_id=tenant_id, asset_id=resolved_asset_id, cycle=req.cycle, channels=channels, note=req.note)
    store.baselines[resolved_asset_id] = bl
    return bl


@router.post("/assets/{asset_id}/baseline/verify-signoff", response_model=PostRepairSignoffResponse)
async def verify_baseline_signoff(
    asset_id: str,
    req: PostRepairSignoffRequest,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> PostRepairSignoffResponse:
    """
    Stage-2 Post-Repair Baseline v2 independent sign-off endpoint.
    Advances maturation ONLY when Stage 1 clean active windows + sign-off are satisfied.
    """
    resolved_asset = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    checked = pipeline.verify_baseline_v2_signoff(
        asset_id=resolved_asset,
        baseline_id=req.baseline_id,
        verifier_id=req.verifier_id,
        approve=True,
    )
    get_supabase_workspace_client().insert_linked_event(
        event_id=f"signoff_{uuid4().hex[:10]}",
        record_id=checked.baseline_id,
        event_type="BASELINE_V2_SIGNOFF",
        detail=f"{req.notes or 'Post-repair steady telemetry verified'} ({checked.clean_active_windows}/{checked.required_active_windows} clean windows)",
        recorded_by=req.verifier_id,
    )
    is_promoted = checked.validity_status.value == "VERIFIED"
    return PostRepairSignoffResponse(
        baseline_id=checked.baseline_id,
        asset_id=checked.asset_id,
        validity_status=checked.validity_status.value,
        maturation_stage=checked.maturation_stage,
        clean_active_windows=checked.clean_active_windows,
        required_active_windows=checked.required_active_windows,
        independently_verified=checked.independently_verified,
        signoff_actor=checked.signoff_actor,
        signoff_at=checked.signoff_at,
        message=(
            f"{checked.baseline_id} verified and promoted ({checked.clean_active_windows}/{checked.required_active_windows} LOADED windows)."
            if is_promoted
            else f"Stage-2 sign-off recorded for {checked.baseline_id}; awaiting Stage-1 completion ({checked.clean_active_windows}/{checked.required_active_windows} clean LOADED windows)."
        ),
    )


def _metropt_episode_telemetry(asset_id: str, episode: str = "APR_18") -> Dict[str, Any]:
    """Extracts genuine UCI MetroPT-3 telemetry channels & ~10s replay trend for live operator display."""
    settings = get_settings()
    adapter = MetroPTAdapter(settings.get_metropt_data_path())
    profile = get_dataset_profile_service().get_profile_for_asset(asset_id)

    ep_map = {
        "APU-TRN-01": episode or "APR_18",
        "APU-TRN-02": "FEB_HEALTHY",
        "APU-TRN-03": "MAY_29",
        "APU-TRN-04": "JUN_05_08",
        "APU-01": episode or "APR_18",
        "APU-02": "FEB_HEALTHY",
        "APU-03": "MAY_29",
        "APU-04": "JUN_05_08",
    }
    ep_key = ep_map.get(asset_id, episode or "APR_18")
    try:
        df = adapter.load_episode_dataframe(episode_id=ep_key)
    except Exception:
        df = None

    if df is not None and df.height > 0:
        # Build chronological ~5-minute window summary points up to 12 points for crisp SVG chart
        windows = adapter.build_window_slices(df, window_seconds=300)
        # Pick representative slice around active fault / deviation if APR_18/MAY_29/JUN_05_08
        if len(windows) > 12:
            if ep_key in ("APR_18", "MAY_29"):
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
        return {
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

    # Clean non-file fallback derived from APU-01 episode specs
    return {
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


@router.get("/assets/{asset_id}/telemetry")
async def get_asset_telemetry(
    asset_id: str,
    episode: Optional[str] = Query(None, description="Optional MetroPT-3 episode filter"),
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> Dict[str, Any]:
    resolved_asset = "APU-TRN-01" if asset_id == "APU-01" else asset_id
    if store.sb.connected:
        real_feed = store.sb.fetch_real_telemetry(resolved_asset, episode=episode)
        if real_feed:
            real_feed["expiry_status"] = compute_asset_expiry_status(
                pipeline, resolved_asset, sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER
            ).model_dump(mode="json")
            return real_feed

    data = _metropt_episode_telemetry(resolved_asset, episode=episode or "APR_18")
    data["expiry_status"] = compute_asset_expiry_status(
        pipeline, resolved_asset, sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER
    ).model_dump(mode="json")
    return data


@router.get("/operations/expiry-status", response_model=ExpiryStatusResponse)
async def get_operations_expiry_status(
    asset_id: str = Query("APU-TRN-01"),
    trigger_sweep: bool = Query(False, description="Optionally execute one idempotent append-only sweep check"),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> ExpiryStatusResponse:
    if trigger_sweep:
        sweep_expired_decisions_once(pipeline)
    return compute_asset_expiry_status(
        pipeline=pipeline,
        asset_id=asset_id,
        ttl_seconds=900,
        sweeper_enabled=get_settings().ENABLE_TTL_SWEEPER,
    )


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
        "claim_id": f"CLM-APU-{len(current) + 1}-{uuid4().hex[:4].upper()}",
        "asset_id": req.asset_id.strip(),
        "rental_party": req.rental_party.strip(),
        "component": req.component_name.strip(),
        "amount_demo_usd": req.amount_demo_usd,
        "status": "Submitted · under insurer review",
    }
    store.claims.insert(0, c)
    store.sb.insert_claim(
        claim_id=c["claim_id"],
        tenant_id="metro_insurer",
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
        {"title": "Handover baseline BL-APU01-v1 recorded", "detail": "APU-01 · Feb 1, 2020 Healthy LOADED envelope", "timestamp": "2020-02-01T08:00:00Z"},
        {"title": "Apr 18 Air Leak & Oil Temp deviation detected", "detail": "APU-01 · LOADED TP2 7.38 bar, DV_pressure 2.01 bar, Oil_temp 76.1 °C", "timestamp": "2020-04-18T00:30:00Z"},
        {"title": "Post-repair Baseline BL-APU01-v2 Stage-1 tracking", "detail": "APU-01 · Jun 8 recovery active clean LOADED windows", "timestamp": "2020-06-08T11:50:00Z"},
    ]
    for act in replay.live_operator_actions:
        items.insert(0, {
            "title": f"Operator decision recorded: {act['action']}",
            "detail": f"Asset {act['asset_id']} · execution_confirmed={act['execution_confirmed']}",
            "timestamp": act["recorded_at"],
        })
    return items
