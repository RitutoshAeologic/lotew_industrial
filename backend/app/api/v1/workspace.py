"""
Role-Based Workspace Domain Endpoints (Admin, Yard, Operator, Insurer).
Replaces browser-only mock arrays with real FastAPI endpoints using fictional demo identities.
"""

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .replay import get_pipeline_service, get_replay_service
from ...core.database import DatabaseService
from ...services.industrial_pipeline import IndustrialPipelineService
from ...services.replay_service import ReplayService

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


class WorkspaceStore:
    def __init__(self):
        self._sb = DatabaseService()._supabase_client
        self.tenants: List[Dict[str, Any]] = [
            {"id": "TEN-001", "name": "Demo Rental Yard", "industry": "Equipment rental", "access": "Active"},
            {"id": "TEN-002", "name": "Demo Contractor Ltd", "industry": "Fleet operator", "access": "Active"},
            {"id": "TEN-003", "name": "Demo Insurer Co.", "industry": "Insurance", "access": "Read-only"},
            {"id": "TEN-004", "name": "Hydraulic Demo Lab", "industry": "Dataset sandbox", "access": "Sandbox"},
        ]
        self.users: List[Dict[str, Any]] = [
            {"id": 1, "name": "Lotew Super Admin", "email": "admin@lotew.io", "role": "Platform admin", "scope": "All tenants", "status": "Active"},
            {"id": 2, "name": "Rental Yard Manager", "email": "manager@yard.example.test", "role": "Asset owner", "scope": "Demo Rental Yard", "status": "Active"},
            {"id": 3, "name": "Fleet Operator", "email": "operator@contractor.example.test", "role": "Operator", "scope": "Demo Contractor Ltd", "status": "Active"},
            {"id": 4, "name": "Insurer Claims Adjuster", "email": "claims@insurer.example.test", "role": "Insurer read-only", "scope": "Demo Insurer Co.", "status": "Active"},
        ]
        self.assets: List[Dict[str, Any]] = [
            {"asset_id": "EX-204", "tenant": "Demo Rental Yard", "type": "Excavator", "components": ["Axial piston main pump", "Hydraulic circuit"], "status": "Active"},
            {"asset_id": "BOB-018", "tenant": "Demo Rental Yard", "type": "Skid-steer loader", "components": ["Hydraulic circuit"], "status": "Active"},
            {"asset_id": "EX-117", "tenant": "Demo Contractor Ltd", "type": "Excavator", "components": ["Main boom cylinder"], "status": "In operation"},
            {"asset_id": "LD-032", "tenant": "Demo Contractor Ltd", "type": "Wheel loader", "components": ["Transmission"], "status": "Inspection due"},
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
                "channels": [{"channel": "PS1", "value": 152.0, "unit": "bar", "band": "150.0-160.0 bar"}],
            },
            "EX-117": {
                "asset_id": "EX-117",
                "cycle": 1100,
                "baseline_version": "BL-EX117-v1",
                "validity_status": "UNVERIFIED_STABILITY",
                "note": "Recorded handover measurements only.",
                "channels": [{"channel": "PS1", "value": 154.5, "unit": "bar", "band": "150.0-160.0 bar"}],
            },
        }
        self.claims: List[Dict[str, Any]] = [
            {"claim_id": "DEMO-CLM-204", "asset_id": "EX-204", "rental_party": "Demo Contractor Ltd", "component": "Axial piston main pump", "amount_demo_usd": 18500.0, "status": "Submitted · under insurer review"},
            {"claim_id": "DEMO-CLM-188", "asset_id": "BOB-018", "rental_party": "Demo Site Co.", "component": "Lift arm pin", "amount_demo_usd": 3200.0, "status": "Evidence requested"},
        ]
        self._sync_claims_from_sb()

    def _sync_claims_from_sb(self) -> None:
        if not self._sb:
            return
        try:
            res = self._sb.schema("industrial").table("claims").select("*").execute()
            if res.data:
                self.claims = [
                    {
                        "claim_id": r["claim_id"],
                        "asset_id": r["asset_id"],
                        "rental_party": r["rental_party"],
                        "component": r["component_name"],
                        "amount_demo_usd": r["amount_demo_usd"],
                        "status": r["status"],
                    }
                    for r in res.data
                ]
            else:
                for c in self.claims:
                    self._sb.schema("industrial").table("claims").upsert({
                        "claim_id": c["claim_id"],
                        "tenant_id": "TEN-001",
                        "asset_id": c["asset_id"],
                        "rental_party": c["rental_party"],
                        "component_name": c["component"],
                        "amount_demo_usd": c["amount_demo_usd"],
                        "status": c["status"],
                    }).execute()
        except Exception:
            pass


@lru_cache()
def get_workspace_store() -> WorkspaceStore:
    return WorkspaceStore()


@router.get("/admin/overview")
async def admin_overview(
    store: WorkspaceStore = Depends(get_workspace_store),
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
) -> Dict[str, Any]:
    return {
        "tenants_count": len(store.tenants),
        "assets_count": len(store.assets),
        "users_count": len(store.users),
        "sealed_records_count": len(pipeline.sealed_records),
        "is_simulated_demo": True,
    }


@router.get("/tenants")
async def list_tenants(store: WorkspaceStore = Depends(get_workspace_store)) -> List[Dict[str, Any]]:
    return store.tenants


@router.post("/tenants")
async def create_tenant(req: TenantCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    t = {"id": f"TEN-00{len(store.tenants) + 1}", "name": req.name, "industry": req.industry, "access": req.access}
    store.tenants.append(t)
    return t


@router.get("/datasets")
async def list_datasets() -> Dict[str, Any]:
    return {
        "pilot_enabled": "UCI Hydraulic Systems",
        "datasets": [
            {"name": "UCI Hydraulic Systems", "tenant": "Hydraulic Demo Lab", "format": "CSV / TXT", "records": "2,205 cycles", "status": "PILOT_ENABLED"},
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
    if tenant_name:
        return [a for a in store.assets if a["tenant"] == tenant_name]
    return store.assets


@router.post("/assets")
async def create_asset(req: AssetCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    a = {"asset_id": req.asset_id, "tenant": req.tenant_name, "type": req.asset_type, "components": req.components, "status": "Active"}
    store.assets.insert(0, a)
    return a


@router.get("/assets/{asset_id}/baseline")
async def get_asset_baseline(asset_id: str, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    if asset_id not in store.baselines:
        raise HTTPException(status_code=404, detail=f"Baseline for {asset_id} not found")
    return store.baselines[asset_id]


@router.get("/assets/{asset_id}/telemetry")
async def get_asset_telemetry(asset_id: str) -> Dict[str, Any]:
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
        ],
        "history_series": [{"cycle": 1100, "ps1": 154.5, "fs1": 19.1, "ts1": 33.5}],
    }


@router.get("/users")
async def list_users(store: WorkspaceStore = Depends(get_workspace_store)) -> List[Dict[str, Any]]:
    return store.users


@router.post("/users")
async def create_user(req: UserCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    new_id = max((u["id"] for u in store.users), default=0) + 1
    u = {"id": new_id, "name": req.name, "email": req.email, "role": req.role, "scope": req.scope, "status": "Active"}
    store.users.append(u)
    return u


@router.patch("/users/{user_id}")
async def update_user(user_id: int, req: UserUpdate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    for u in store.users:
        if u["id"] == user_id:
            if req.role is not None:
                u["role"] = req.role
            if req.scope is not None:
                u["scope"] = req.scope
            if req.status is not None:
                u["status"] = req.status
            return u
    raise HTTPException(status_code=404, detail="User not found")


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, str]:
    for u in store.users:
        if u["id"] == user_id:
            if u["email"] == "admin@lotew.io":
                raise HTTPException(status_code=400, detail="Cannot delete primary Platform Administrator")
            store.users = [x for x in store.users if x["id"] != user_id]
            return {"status": "DELETED"}
    raise HTTPException(status_code=404, detail="User not found")


@router.get("/claims")
async def list_claims(store: WorkspaceStore = Depends(get_workspace_store)) -> List[Dict[str, Any]]:
    return store.claims


@router.post("/claims")
async def create_claim(req: ClaimCreate, store: WorkspaceStore = Depends(get_workspace_store)) -> Dict[str, Any]:
    c = {
        "claim_id": f"DEMO-CLM-{len(store.claims) + 205}",
        "asset_id": req.asset_id,
        "rental_party": req.rental_party,
        "component": req.component_name,
        "amount_demo_usd": req.amount_demo_usd,
        "status": "Submitted · under insurer review",
    }
    store.claims.insert(0, c)
    if store._sb:
        try:
            store._sb.schema("industrial").table("claims").upsert({
                "claim_id": c["claim_id"],
                "tenant_id": "TEN-001",
                "asset_id": c["asset_id"],
                "rental_party": c["rental_party"],
                "component_name": c["component"],
                "amount_demo_usd": c["amount_demo_usd"],
                "status": c["status"],
            }).execute()
        except Exception:
            pass
    return c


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

