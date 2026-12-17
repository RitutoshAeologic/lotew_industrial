"""
Action-Specific Authority, Retrospective Replay & Record Verification Endpoints.
"""

from functools import lru_cache
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from ...core.config import get_settings
from ...models.authority import (
    ActionEvaluationRequest,
    BaselineRecord,
    CausalObservationInput,
    ChainVerificationRequest,
    ChainVerificationResponse,
    DecisionRecord8Field,
    LaterOutcomeEvent,
    ProposedActionType,
)
from ...models.replay import (
    AlertActionRequest,
    AlertActionResponse,
    ClaimDeterminationRequest,
    ClaimDeterminationResponse,
    DecisionRecordResponse,
    ReplayEvaluationRequest,
)
from ...services.auth_service import AuthUser, get_current_user, require_roles
from ...services.authority_engine import AuthorityEngine, FROZEN_ACTION_STANDARDS
from ...services.industrial_pipeline import EndToEndPipelineResponse, IndustrialPipelineService, get_shared_pipeline_service
from ...services.replay_service import ReplayService
from ...services.supabase_store import get_supabase_workspace_client

logger = logging.getLogger("lotew.industrial.api.replay")
router = APIRouter(
    prefix="/api/v1/industrial",
    tags=["Authority Evaluation & Retrospective Replay"],
    dependencies=[Depends(get_current_user)],
)

_FALLBACK_CLAIM_INSURER: Dict[str, str] = {
    "CLM-APUTRN01-2020-04": "INS-METRO-01",
    "CLM-APUTRN01-2020-05": "INS-IBERIA-02",
    "CLM-APUTRN01-2020-07": "INS-IBERIA-02",
    "CLM-APUTRN01-2020-06": "INS-EURO-03",
}

_SCENARIO_MONTH_TOKEN: Dict[str, str] = {
    "SCENARIO_A": "2020-04",
    "SCENARIO_A2": "2020-04",
    "SCENARIO_B": "2020-07",
    "SCENARIO_C": "2020-06",
}


_FALLBACK_CLAIMS: list[Dict[str, Any]] = [
    {
        "claim_id": "CLM-APUTRN01-2020-04",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "assigned_insurer_id": "INS-METRO-01",
        "incident_start_time": "2020-04-18T00:00:00Z",
        "replay_scope": "CLAIM_WINDOW_ONLY",
    },
    {
        "claim_id": "CLM-APUTRN01-2020-07",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "assigned_insurer_id": "INS-IBERIA-02",
        "incident_start_time": "2020-07-15T14:30:00Z",
        "replay_scope": "CLAIM_WINDOW_ONLY",
    },
    {
        "claim_id": "CLM-APUTRN01-2020-06",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "assigned_insurer_id": "INS-EURO-03",
        "incident_start_time": "2020-06-05T10:00:00Z",
        "replay_scope": "CLAIM_WINDOW_ONLY",
    },
]


def _assert_tenant_match(user: AuthUser, tenant_id: str) -> None:
    if user.role == "admin":
        return
    if user.tenant_id and tenant_id != user.tenant_id:
        raise HTTPException(status_code=403, detail=f"Access denied for tenant '{tenant_id}'.")


def _insurer_can_access_claim(claim: Dict[str, Any], user: AuthUser) -> bool:
    if not user.insurer_org_id or claim.get("assigned_insurer_id") != user.insurer_org_id:
        return False
    reviewer = str(claim.get("assigned_reviewer_email") or "").strip().lower()
    if reviewer and reviewer != user.email.strip().lower():
        return False
    return True


def _get_insurer_claims(user: AuthUser) -> list[Dict[str, Any]]:
    sb = get_supabase_workspace_client()
    fetched = sb.fetch_claims() if sb.connected else None
    claims = _FALLBACK_CLAIMS if fetched is None else fetched
    return [c for c in claims if _insurer_can_access_claim(c, user)]


@lru_cache()
def get_replay_service() -> ReplayService:
    return ReplayService()


@lru_cache()
def get_authority_engine() -> AuthorityEngine:
    return AuthorityEngine()


def get_pipeline_service() -> IndustrialPipelineService:
    return get_shared_pipeline_service()


@router.post("/authority/evaluate", response_model=DecisionRecord8Field, summary="Evaluate Proposed Action Against Frozen ActionStandard")
def evaluate_action_authority(
    req: ActionEvaluationRequest,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Evaluates causal observations (available_time <= cutoff_time) for a specific proposed action:
    returns ACT, WAIT, GET_MORE_EVIDENCE, or ENGINE_ERROR with 8 semantic fields & SHA-256 chain.
    Stores the issued record in pipeline.sealed_records sequentially for immediate GET /records & outcome linking.
    """
    _assert_tenant_match(current_user, req.tenant_id)
    if current_user.role == "operator":
        from .workspace import _assert_asset_access, get_workspace_store

        _assert_asset_access(current_user, req.asset_id, get_workspace_store())
    return pipeline.evaluate_and_seal(req)


@router.get("/authority/standards", summary="List Frozen & Configured Action Standards")
def list_action_standards(profile_id: Optional[str] = None) -> Dict[str, Any]:
    from ...services.supabase_store import get_supabase_workspace_client

    sb_rows = get_supabase_workspace_client().fetch_action_standards() or []
    standards_items = [
        v for v in FROZEN_ACTION_STANDARDS.values()
        if profile_id is None or v.profile_id == profile_id
    ]
    if profile_id is None:
        # Default list shows active MetroPT-3 standards in `standards` while preserving custom/other overrides
        metro_items = [v for v in FROZEN_ACTION_STANDARDS.values() if v.profile_id == "metropt3_air_compressor"]
        standards_items = metro_items or list(FROZEN_ACTION_STANDARDS.values())

    frozen_ids = {v.standard_id for v in FROZEN_ACTION_STANDARDS.values()}
    custom_standards = [r for r in sb_rows if r.get("standard_id") not in frozen_ids]
    return {
        "status": "PROVISIONAL_ILLUSTRATIVE",
        "active_profile_id": profile_id or "metropt3_air_compressor",
        "standards": {v.action.value: v.model_dump(mode="json") for v in standards_items},
        "custom_standards": custom_standards,
    }


@router.post("/records/verify", response_model=ChainVerificationResponse, summary="Verify 8-Field Decision Record Chain")
def verify_record_chain(
    req: ChainVerificationRequest,
    engine: AuthorityEngine = Depends(get_authority_engine),
):
    """
    Recomputes canonical SHA-256 digests and linear chain links against optional trusted head.
    Fails on any 1-byte tamper, reorder, or entry removal.
    """
    return engine.verify_chain(req)


class PipelineExecuteRequest(ActionEvaluationRequest):
    observation: CausalObservationInput
    observations: list[CausalObservationInput] = []


@router.post("/pipeline/execute", response_model=EndToEndPipelineResponse, summary="Execute Full 8-Stage Industrial Pipeline")
def execute_full_pipeline(
    req: PipelineExecuteRequest,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Runs Quality Gate -> Cleanup Audit -> Backbone/Transition/Baseline -> Industrial SPIN -> AuthorityEngine.
    """
    _assert_tenant_match(current_user, req.tenant_id)
    _assert_tenant_match(current_user, req.observation.tenant_id)
    if current_user.role == "operator":
        from .workspace import _assert_asset_access, get_workspace_store

        _assert_asset_access(current_user, req.asset_id, get_workspace_store())
    return pipeline.execute_end_to_end(
        obs=req.observation,
        proposed_action=req.proposed_action,
        baseline=req.baseline,
        cutoff_time=req.cutoff_time,
        history_observations=req.observations,
    )


@router.post("/records/{record_id}/outcomes", response_model=DecisionRecord8Field, summary="Append Linked Outcome Without Mutating Sealed Digest")
def append_record_outcome(
    record_id: str,
    event: LaterOutcomeEvent,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    existing = pipeline.sealed_records.get(record_id)
    if existing is not None:
        _assert_tenant_match(current_user, existing.tenant_id)
        if current_user.role == "operator":
            from .workspace import _assert_asset_access, get_workspace_store

            _assert_asset_access(current_user, existing.asset_id, get_workspace_store())
    try:
        return pipeline.append_later_outcome(record_id, event)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/replay/evaluate", response_model=DecisionRecordResponse, summary="Evaluate Retrospective Replay at Cutoff Cycle T")
def evaluate_replay(
    req: ReplayEvaluationRequest,
    service: ReplayService = Depends(get_replay_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "insurer")),
):
    """
    Reconstructs evidence knowable strictly up to cutoff_cycle (1665 -> 1811 -> 1826 illustrative monotonic index).
    Evaluates each proposed action separately; Scenario A and Scenario A2 remain immutable.
    """
    insurer_id = req.insurer_id or "INS-DEMO-01"
    if current_user.role == "insurer":
        insurer_id = current_user.insurer_org_id or insurer_id
        assigned = _get_insurer_claims(current_user)
        if not assigned:
            raise HTTPException(
                status_code=403,
                detail="Access denied: no claims assigned to your insurer organization.",
            )
        allowed_tenants = {str(c.get("tenant_id") or "metro_porto") for c in assigned}
        if req.tenant_id not in allowed_tenants:
            raise HTTPException(status_code=403, detail=f"Access denied for tenant '{req.tenant_id}'.")
        allowed_assets = {c.get("asset_id") for c in assigned}
        if req.asset_id not in allowed_assets:
            raise HTTPException(status_code=403, detail=f"Access denied for asset '{req.asset_id}'.")
        month_tok = _SCENARIO_MONTH_TOKEN.get(req.scenario_id)
        if month_tok and all(c.get("replay_scope", "CLAIM_WINDOW_ONLY") != "FULL_ASSET_HISTORY" for c in assigned):
            accepted_tokens = ("2020-07", "2020-05") if month_tok == "2020-07" else (month_tok,)
            matches_window = any(
                any(str(c.get("incident_start_time") or c.get("claim_id") or "").find(tok) != -1 for tok in accepted_tokens)
                for c in assigned
            )
            if not matches_window:
                raise HTTPException(
                    status_code=403,
                    detail=f"Access denied: scenario '{req.scenario_id}' is outside your assigned claim window.",
                )
    else:
        _assert_tenant_match(current_user, req.tenant_id)
    try:
        return service.evaluate_replay(
            tenant_id=req.tenant_id,
            asset_id=req.asset_id,
            cutoff_cycle=req.cutoff_cycle,
            scenario_id=req.scenario_id,
            user_role=req.user_role,
            insurer_id=insurer_id,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error evaluating replay: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/claims/determine", response_model=ClaimDeterminationResponse, summary="Record Independent Insurer Note")
def determine_claim(
    req: ClaimDeterminationRequest,
    service: ReplayService = Depends(get_replay_service),
    current_user: AuthUser = Depends(require_roles("admin", "insurer")),
):
    """
    Records insurer's own independent note separately from Lotew's Core authority evaluation.
    """
    if current_user.role == "insurer":
        claims = _get_insurer_claims(current_user)
        matched = next((c for c in claims if c.get("claim_id") == req.claim_id), None)
        if not matched:
            raise HTTPException(
                status_code=403,
                detail=f"Access denied: claim '{req.claim_id}' is not assigned to your insurer account.",
            )
    stamped_req = req.model_copy(update={"reviewer_user_id": current_user.email})
    try:
        return service.determine_claim(stamped_req)
    except Exception as e:
        logger.error(f"Error recording insurer note: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/operations/alert-action", response_model=AlertActionResponse, summary="Log Operator Live Decision")
def record_operator_action(
    req: AlertActionRequest,
    service: ReplayService = Depends(get_replay_service),
    current_user: AuthUser = Depends(require_roles("admin", "yard", "operator")),  # "inspector" commented out until client requests it
):
    """
    Logs operator decision in the live workspace without mutating issued historical replay scenarios.
    """
    if current_user.role != "admin":
        sb = get_supabase_workspace_client()
        assets = (sb.fetch_assets() if sb.connected else None) or []
        resolved = "APU-TRN-01" if req.asset_id == "APU-01" else req.asset_id
        matched = next((a for a in assets if a.get("asset_id") in (req.asset_id, resolved)), None)
        asset_tenant = str(matched.get("tenant_id") or "metro_porto") if matched else "metro_porto"
        if asset_tenant != current_user.tenant_id:
            raise HTTPException(
                status_code=403,
                detail=f"Cross-tenant access denied for asset '{req.asset_id}'.",
            )
        if current_user.role == "operator":
            from .workspace import _assert_asset_access, get_workspace_store

            _assert_asset_access(current_user, req.asset_id, get_workspace_store())
    stamped_req = req.model_copy(update={"operator_user_id": current_user.email})
    try:
        return service.record_operator_action(stamped_req)
    except Exception as e:
        logger.error(f"Error logging alert action: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/claims/{claim_id}/dossier", summary="Download Self-Contained Verifiable Decision Pack ZIP")
def download_dossier(
    claim_id: str,
    service: ReplayService = Depends(get_replay_service),
    current_user: AuthUser = Depends(get_current_user),
):
    """
    Generates a ZIP archive containing decision_record.json, decision_summary_report.txt, and verify_chain.py.
    """
    sb = get_supabase_workspace_client()
    fetched = sb.fetch_claims() if sb.connected else None
    claims = _FALLBACK_CLAIMS if fetched is None else fetched
    matched = next((c for c in claims if c.get("claim_id") == claim_id), None)

    if current_user.role == "insurer":
        if not matched or not _insurer_can_access_claim(matched, current_user):
            raise HTTPException(
                status_code=403,
                detail="Access denied: claim is not assigned to you or your insurer organization.",
            )
    elif current_user.role == "operator":
        from .workspace import _allowed_asset_ids_for_operator, get_workspace_store

        op_store = get_workspace_store()
        claim_asset = str((matched or {}).get("asset_id") or "")
        claim_tenant = str((matched or {}).get("tenant_id") or "metro_porto")
        if claim_tenant != current_user.tenant_id or claim_asset not in _allowed_asset_ids_for_operator(current_user, op_store):
            raise HTTPException(
                status_code=403,
                detail="Access denied: dossier asset is not assigned to your operator account.",
            )
    elif current_user.role != "admin":
        claim_tenant = str((matched or {}).get("tenant_id") or "metro_porto")
        if claim_tenant != current_user.tenant_id:
            raise HTTPException(
                status_code=403,
                detail=f"Cross-tenant access denied for claim '{claim_id}'.",
            )

    resolved_tenant = str((matched or {}).get("tenant_id") or "metro_porto")
    resolved_asset = str((matched or {}).get("asset_id") or "APU-TRN-01")
    inc_str = f"{(matched or {}).get('incident_start_time') or ''} {claim_id}"
    resolved_scenario = (
        "SCENARIO_B" if ("2020-07" in inc_str or "2020-05" in inc_str) else "SCENARIO_C" if "2020-06" in inc_str else "SCENARIO_A"
    )
    try:
        zip_buf = service.generate_dossier_zip(
            claim_id=claim_id,
            tenant_id=resolved_tenant,
            asset_id=resolved_asset,
            scenario_id=resolved_scenario,
        )
        return StreamingResponse(
            zip_buf,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=lotew_decision_pack_{claim_id}.zip"},
        )
    except Exception as e:
        logger.error(f"Error generating dossier zip: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/replay/demo-fixtures", summary="Get MetroPT-3 MVP Fixtures & Scenarios")
def get_demo_fixtures() -> Dict[str, Any]:
    """
    Returns MetroPT-3 Air Production Unit fixtures and Provisional MVP Episode timelines (sandbox only).
    """
    if not get_settings().ENABLE_SANDBOX_CONTROLS:
        raise HTTPException(status_code=404, detail="Sandbox demo fixtures are disabled in production.")
    return {
        "is_simulated_demo": False,
        "dataset": "UCI MetroPT-3 (#791)",
        "provisional_status": "PROVISIONAL_ILLUSTRATIVE",
        "personas": [
            {
                "id": "lotew_admin",
                "name": "Lotew Platform Admin",
                "email": "admin@lotew-demo.example.test",
                "role": "SUPER_ADMIN",
                "scope": "Platform Administration & Dataset Profiles",
            },
            {
                "id": "demo_yard",
                "name": "Metro Fleet Engineering",
                "email": "fleet@metro-porto.example.test",
                "role": "ASSET_OWNER",
                "tenant_id": "metro_porto",
                "scope": "Metro do Porto — Fleet Engineering",
            },
            {
                "id": "demo_operator",
                "name": "Metro Control Room Operator",
                "email": "operator@metro-ops.example.test",
                "role": "FLEET_OPERATOR",
                "tenant_id": "metro_porto",
                "scope": "Metro do Porto — Fleet Engineering",
            },
            {
                "id": "demo_insurer",
                "name": "Equipment Underwriting Reviewer",
                "email": "claims@metro-insurer.example.test",
                "role": "INSURER_REVIEWER",
                "insurer_id": "INS-DEMO-01",
                "scope": "Transit Equipment Insurer (Read-Only)",
            },
        ],
        "demo_case": {
            "case_id": "CLM-APU01-2020-04",
            "asset_id": "APU-01",
            "policy_number": "POL-METRO-8812",
            "baseline_cycle": 1,
            "evaluation_cycle": 4,
            "outcome_cycle": 6,
            "cycle_note": "5-minute authoritative windows mapped over UCI MetroPT-3 ~10s raw telemetry.",
        },
        "cycles": [
            {
                "cycle_id": 1,
                "label": "Healthy Handover Baseline BL-APU01-v1 (Feb 1, 2020)",
                "status": "VERIFIED",
                "tp2_bar": 9.12,
                "tp3_bar": 9.05,
                "oil_temp_degc": 56.2,
                "description": "LOADED median TP2=9.12 bar, DV_pressure=-0.02 bar, Oil_temperature=56.2 °C.",
            },
            {
                "cycle_id": 4,
                "label": "Apr 18 Air Leak & Temp Deviation (Window #4)",
                "status": "DEVIATION",
                "tp2_bar": 7.38,
                "tp3_bar": 8.78,
                "oil_temp_degc": 76.1,
                "description": "LOADED window showing DV_pressure=2.01 bar, Oil_temperature=76.1 °C, TP2=7.38 bar.",
            },
            {
                "cycle_id": 6,
                "label": "Post-Cutoff Progression / Jun 8 Post-Repair Recovery",
                "status": "POST_REPAIR_BL_V2",
                "tp2_bar": 8.45,
                "tp3_bar": 8.62,
                "oil_temp_degc": 60.5,
                "description": "Episode outcome or Stage 1/2 post-repair Baseline v2 recovery check.",
            },
        ],
    }
