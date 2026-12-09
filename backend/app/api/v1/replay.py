"""
Action-Specific Authority, Retrospective Replay & Record Verification Endpoints.
"""

from functools import lru_cache
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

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
from ...services.authority_engine import AuthorityEngine, FROZEN_ACTION_STANDARDS
from ...services.industrial_pipeline import EndToEndPipelineResponse, IndustrialPipelineService, get_shared_pipeline_service
from ...services.replay_service import ReplayService

logger = logging.getLogger("lotew.industrial.api.replay")
router = APIRouter(prefix="/api/v1/industrial", tags=["Authority Evaluation & Retrospective Replay"])


@lru_cache()
def get_replay_service() -> ReplayService:
    return ReplayService()


@lru_cache()
def get_authority_engine() -> AuthorityEngine:
    return AuthorityEngine()


def get_pipeline_service() -> IndustrialPipelineService:
    return get_shared_pipeline_service()


@router.post("/authority/evaluate", response_model=DecisionRecord8Field, summary="Evaluate Proposed Action Against Frozen ActionStandard")
async def evaluate_action_authority(
    req: ActionEvaluationRequest,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
):
    """
    Evaluates causal observations (available_time <= cutoff_time) for a specific proposed action:
    returns ACT, WAIT, GET_MORE_EVIDENCE, or ENGINE_ERROR with 8 semantic fields & SHA-256 chain.
    Stores the issued record in pipeline.sealed_records sequentially for immediate GET /records & outcome linking.
    """
    return pipeline.evaluate_and_seal(req)


@router.get("/authority/standards", summary="List Frozen & Configured Action Standards")
async def list_action_standards(profile_id: Optional[str] = None) -> Dict[str, Any]:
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
async def verify_record_chain(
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
async def execute_full_pipeline(
    req: PipelineExecuteRequest,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
):
    """
    Runs Quality Gate -> Cleanup Audit -> Backbone/Transition/Baseline -> Industrial SPIN -> AuthorityEngine.
    """
    return pipeline.execute_end_to_end(
        obs=req.observation,
        proposed_action=req.proposed_action,
        baseline=req.baseline,
        cutoff_time=req.cutoff_time,
        history_observations=req.observations,
    )


@router.post("/records/{record_id}/outcomes", response_model=DecisionRecord8Field, summary="Append Linked Outcome Without Mutating Sealed Digest")
async def append_record_outcome(
    record_id: str,
    event: LaterOutcomeEvent,
    pipeline: IndustrialPipelineService = Depends(get_pipeline_service),
):
    try:
        return pipeline.append_later_outcome(record_id, event)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/replay/evaluate", response_model=DecisionRecordResponse, summary="Evaluate Retrospective Replay at Cutoff Cycle T")
async def evaluate_replay(
    req: ReplayEvaluationRequest,
    service: ReplayService = Depends(get_replay_service),
):
    """
    Reconstructs evidence knowable strictly up to cutoff_cycle (1665 -> 1811 -> 1826 illustrative monotonic index).
    Evaluates each proposed action separately; Scenario A and Scenario A2 remain immutable.
    """
    try:
        return service.evaluate_replay(
            tenant_id=req.tenant_id,
            asset_id=req.asset_id,
            cutoff_cycle=req.cutoff_cycle,
            scenario_id=req.scenario_id,
            user_role=req.user_role,
            insurer_id=req.insurer_id or "INS-DEMO-01",
        )
    except Exception as e:
        logger.error(f"Error evaluating replay: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/claims/determine", response_model=ClaimDeterminationResponse, summary="Record Independent Insurer Note")
async def determine_claim(
    req: ClaimDeterminationRequest,
    service: ReplayService = Depends(get_replay_service),
):
    """
    Records insurer's own independent note separately from Lotew's Core authority evaluation.
    """
    try:
        return service.determine_claim(req)
    except Exception as e:
        logger.error(f"Error recording insurer note: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/operations/alert-action", response_model=AlertActionResponse, summary="Log Operator Live Decision")
async def record_operator_action(
    req: AlertActionRequest,
    service: ReplayService = Depends(get_replay_service),
):
    """
    Logs operator decision in the live workspace without mutating issued historical replay scenarios.
    """
    try:
        return service.record_operator_action(req)
    except Exception as e:
        logger.error(f"Error logging alert action: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/claims/{claim_id}/dossier", summary="Download Self-Contained Verifiable Decision Pack ZIP")
async def download_dossier(
    claim_id: str,
    service: ReplayService = Depends(get_replay_service),
):
    """
    Generates a ZIP archive containing decision_record.json, decision_summary_report.txt, and verify_chain.py.
    """
    try:
        zip_buf = service.generate_dossier_zip(claim_id)
        return StreamingResponse(
            zip_buf,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=lotew_decision_pack_{claim_id}.zip"},
        )
    except Exception as e:
        logger.error(f"Error generating dossier zip: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/replay/demo-fixtures", summary="Get MetroPT-3 MVP Fixtures & Scenarios")
async def get_demo_fixtures() -> Dict[str, Any]:
    """
    Returns MetroPT-3 Air Production Unit fixtures and Provisional MVP Episode timelines.
    """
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
                "tenant_id": "metro_ops",
                "scope": "Metro Operations Control",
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
