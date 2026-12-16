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
    tenant_id: str = "metro_porto"
    asset_id: str = "APU-TRN-01"
    cutoff_cycle: int = 4
    scenario_id: str = "SCENARIO_A"  # SCENARIO_A (Apr 18) | SCENARIO_A2 (Apr 18 Inspection) | SCENARIO_B (Jul 15-16 TTL/Hold) | SCENARIO_C (Jun 5-8 Maint & BL-v2)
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
    case_id: str = "CLM-APU01-2020-04"
    asset_id: str = "APU-TRN-01"
    tenant_id: str = "metro_porto"
    profile_id: str = "metropt3_air_compressor"
    operating_context: Optional[str] = None
    expires_at: Optional[datetime] = None
    supersedes_decision_id: Optional[str] = None
    superseded_by_expiry: bool = False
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
    claim_id: str = "CLM-APU01-2020-04"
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
    reviewer_user_id: Optional[str] = None
    note_scope: str = "INDEPENDENT_INSURER_RECORD_NOT_LOTEW_CORE"
    recorded_at: datetime = Field(default_factory=utc_now)
    dossier_download_url: str


class AlertActionRequest(BaseModel):
    asset_id: str = "APU-TRN-01"
    cycle_id: int = 4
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


class PostRepairSignoffRequest(BaseModel):
    """Stage 2 independent sign-off for post-repair Baseline v2 promotion."""
    asset_id: str = "APU-TRN-01"
    baseline_id: str = "BL-APU01-v2"
    verifier_id: str = "admin@lotew.io"
    verifier_provenance_group: str = "INDEPENDENT_QA_SIGN_OFF"
    approve: bool = True
    is_simulated: bool = False
    intervention_documented: Optional[bool] = None
    intervention_reference: Optional[str] = None
    inspection_requirements_satisfied: Optional[bool] = None
    notes: Optional[str] = "Post-repair steady-state telemetry verified."


class PostRepairSignoffResponse(BaseModel):
    baseline_id: str
    asset_id: str
    validity_status: str
    maturation_stage: str
    clean_active_windows: int
    required_active_windows: int
    intervention_documented: bool = False
    intervention_reference: Optional[str] = None
    inspection_requirements_satisfied: bool = False
    independently_verified: bool
    signoff_actor: Optional[str] = None
    signoff_at: Optional[datetime] = None
    signoff_is_simulated: bool = False
    message: str


class ExpiryStatusResponse(BaseModel):
    asset_id: str
    checked_at: datetime = Field(default_factory=utc_now)
    ttl_seconds: int = 900
    last_telemetry_at: Optional[datetime] = None
    active_decision_id: Optional[str] = None
    active_verdict: Optional[str] = None
    expires_at: Optional[datetime] = None
    remaining_seconds: Optional[int] = None
    is_expired: bool = False
    superseded_by_decision_id: Optional[str] = None
    sweeper_enabled: bool = False
