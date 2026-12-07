"""
Pydantic models for Retrospective Replay, Action-Specific Evaluation, and Demo Fixtures.
Aligned with Marcelo Neves's Workflow Realignment:
- Uses 8 semantic fields + ACT / WAIT / GET_MORE_EVIDENCE verdicts
- Removes claim denial, payout approval, breach clauses, and authority_score from Lotew Core
- Uses clearly labeled fictional demo identities and monotonic illustrative cycle index (1665 -> 1811 -> 1826)
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TrajectoryEvent(BaseModel):
    timestamp_utc: str
    cycle_id: int
    event_type: str  # 'HANDOVER_MEASUREMENT', 'TELEMETRY_DEVIATION', 'OPERATOR_DECISION', 'SERVICE_REQUEST', 'OUTCOME_EVENT'
    title: str
    detail: str
    status: str      # 'RECORDED', 'DEVIATION', 'DISMISSED', 'REQUESTED', 'UNKNOWN', 'SIMULATED_OUTCOME'
    evidence_sha256: Optional[str] = None
    provenance_group: str = "PLC_GATEWAY_01"
    is_simulated: bool = True


class ReplayEvaluationRequest(BaseModel):
    tenant_id: str = "TEN-DEMO-YARD-01"
    asset_id: str = "EX-204"
    cutoff_cycle: int = 1811
    scenario_id: str = "SCENARIO_A"  # SCENARIO_A (Alert Dismissed) | SCENARIO_A2 (Service Requested)
    user_role: str = "INSURER_REVIEWER"
    insurer_id: Optional[str] = "INS-DEMO-01"


class ActionVerdictSummary(BaseModel):
    proposed_action: str
    required_standard: str
    verdict: str  # ACT | WAIT | GET_MORE_EVIDENCE | ENGINE_ERROR
    rationale: str
    missing_evidence: List[str]
    what_would_change_this: str
    does_not_authorize_operation: bool = True


class DecisionRecordResponse(BaseModel):
    decision_id: str
    case_id: str = "CASE-DEMO-204"
    asset_id: str = "EX-204"
    tenant_id: str = "TEN-DEMO-YARD-01"
    operator_id: str = "OP-DEMO-01"
    insurer_id: str = "INS-DEMO-01"
    policy_number: str = "POL-DEMO-8812"
    scenario_id: str = "SCENARIO_A"
    cutoff_cycle: int
    cutoff_time_utc: str
    is_simulated: bool = True

    # 8 Semantic Fields (Primary Action + Multi-Action Breakdown)
    proposed_action: str
    evidence_available: List[str]
    missing_evidence: List[str]
    required_standard: str
    verdict: str  # ACT | WAIT | GET_MORE_EVIDENCE | ENGINE_ERROR
    rationale: str
    decision_owner: Dict[str, str]
    later_outcome: str = "UNKNOWN"

    what_would_change_this: str
    evaluations_by_action: List[ActionVerdictSummary] = Field(default_factory=list)
    reconstructed_trajectory: List[TrajectoryEvent]
    canonical_data_sha256: str
    block_hash: str
    previous_hash: str
    block_index: int = 1
    created_at: datetime = Field(default_factory=utc_now)


class ClaimDeterminationRequest(BaseModel):
    """Independent insurer note/determination stored separately from Lotew's Core evaluation."""
    claim_id: str = "CASE-DEMO-204"
    decision_id: str
    determination: str  # Insurer's own status note (e.g., 'UNDER_REVIEW', 'CLOSED_BY_INSURER')
    notes: str
    reviewer_user_id: str = "claims@demo-insurer.example.test"


class ClaimDeterminationResponse(BaseModel):
    determination_id: str
    claim_id: str
    decision_id: str
    status: str
    determination: str
    notes: str
    note_scope: str = "INDEPENDENT_INSURER_RECORD_NOT_LOTEW_CORE"
    recorded_at: datetime = Field(default_factory=utc_now)
    dossier_download_url: str


class AlertActionRequest(BaseModel):
    asset_id: str = "EX-204"
    cycle_id: int = 1811
    action: str  # 'DISMISS_ALERT' or 'RAISE_SERVICE_REQUEST'
    operator_notes: Optional[str] = None
    operator_user_id: str = "operator@demo-contractor.example.test"


class AlertActionResponse(BaseModel):
    status: str
    action: str
    execution_confirmed: bool = False  # Raising a service request does NOT confirm physical machine halt
    outcome_status: str = "UNKNOWN"
    message: str
    timestamp: datetime = Field(default_factory=utc_now)
