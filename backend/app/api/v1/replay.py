"""
Action-Specific Authority, Retrospective Replay & Record Verification Endpoints.
"""

from functools import lru_cache
import logging
from typing import Any, Dict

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
from ...services.industrial_pipeline import EndToEndPipelineResponse, IndustrialPipelineService
from ...services.replay_service import ReplayService

logger = logging.getLogger("lotew.industrial.api.replay")
router = APIRouter(prefix="/api/v1/industrial", tags=["Authority Evaluation & Retrospective Replay"])


@lru_cache()
def get_replay_service() -> ReplayService:
    return ReplayService()


@lru_cache()
def get_authority_engine() -> AuthorityEngine:
    return AuthorityEngine()


@lru_cache()
def get_pipeline_service() -> IndustrialPipelineService:
    return IndustrialPipelineService()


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
async def list_action_standards() -> Dict[str, Any]:
    from ...services.supabase_store import get_supabase_workspace_client

    sb_rows = get_supabase_workspace_client().fetch_action_standards() or []
    frozen_ids = {v.standard_id for v in FROZEN_ACTION_STANDARDS.values()}
    custom_standards = [r for r in sb_rows if r.get("standard_id") not in frozen_ids]
    return {
        "status": "FROZEN_ILLUSTRATIVE_STANDARDS",
        "standards": {k.value: v.model_dump(mode="json") for k, v in FROZEN_ACTION_STANDARDS.items()},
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


@router.get("/replay/demo-fixtures", summary="Get Fictional Demo Fixtures")
async def get_demo_fixtures() -> Dict[str, Any]:
    """
    Returns clearly labeled fictional demo identities and illustrative monotonic cycles (1665 -> 1811 -> 1826).
    """
    return {
        "is_simulated_demo": True,
        "personas": [
            {
                "id": "lotew_admin",
                "name": "Lotew Platform Admin",
                "email": "admin@lotew-demo.example.test",
                "role": "SUPER_ADMIN",
                "scope": "Platform Administration & Standards",
            },
            {
                "id": "demo_yard",
                "name": "Demo Rental Yard Manager",
                "email": "manager@demo-yard.example.test",
                "role": "ASSET_OWNER",
                "tenant_id": "TEN-DEMO-YARD-01",
                "scope": "Demo Rental Yard",
            },
            {
                "id": "demo_operator",
                "name": "Demo Fleet Operator",
                "email": "operator@demo-contractor.example.test",
                "role": "FLEET_OPERATOR",
                "tenant_id": "TEN-DEMO-OP-01",
                "scope": "Demo Contractor Ltd",
            },
            {
                "id": "demo_insurer",
                "name": "Demo Insurer Reviewer",
                "email": "claims@demo-insurer.example.test",
                "role": "INSURER_REVIEWER",
                "insurer_id": "INS-DEMO-01",
                "scope": "Demo Insurer Co. (Read-Only)",
            },
        ],
        "demo_case": {
            "case_id": "CASE-DEMO-204",
            "asset_id": "EX-204",
            "policy_number": "POL-DEMO-8812",
            "baseline_cycle": 1665,
            "evaluation_cycle": 1811,
            "outcome_cycle": 1826,
            "cycle_note": "Illustrative monotonic cycle index grounded in UCI Hydraulic sensor profiles.",
        },
        "cycles": [
            {
                "cycle_id": 1665,
                "label": "Recorded Handover Measurements (Illustrative)",
                "status": "RECORDED_UNVERIFIED",
                "ps1_bar": 155.0,
                "fs1_lpm": 19.2,
                "ts1_degc": 34.0,
                "description": "Single-gateway measurements recorded at handover; not independently verified as full machine health.",
            },
            {
                "cycle_id": 1811,
                "label": "Hydraulic Deviation Cutoff (Illustrative)",
                "status": "DEVIATION",
                "ps1_bar": 145.0,
                "fs1_lpm": 17.5,
                "ts1_degc": 37.5,
                "description": "Consistent with possible internal leak (unconfirmed; single gateway source).",
            },
            {
                "cycle_id": 1826,
                "label": "Subsequent Outcome Event (Simulated)",
                "status": "SIMULATED_OUTCOME",
                "ps1_bar": 215.8,
                "fs1_lpm": 0.0,
                "description": "Simulated post-cutoff outcome; excluded from Cycle 1811 evaluation.",
            },
        ],
    }
