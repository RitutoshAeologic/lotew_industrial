"""
Authority, ActionStandard, and 8-Field Decision Record Models.
Implements Marcelo Neves's Workflow Realignment (ACT / WAIT / GET_MORE_EVIDENCE),
provenance-group dependency tracking, baseline validity, and RFC 8785 chain verification.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuthorityVerdict(str, Enum):
    ACT = "ACT"
    WAIT = "WAIT"
    GET_MORE_EVIDENCE = "GET_MORE_EVIDENCE"
    ENGINE_ERROR = "ENGINE_ERROR"


class ProposedActionType(str, Enum):
    INSPECT_PUMP = "INSPECT_PUMP"
    REPLACE_PUMP = "REPLACE_PUMP"
    CONTINUE_OPERATION = "CONTINUE_OPERATION"


class BaselineValidityStatus(str, Enum):
    UNVERIFIED_STABILITY = "UNVERIFIED_STABILITY"
    VERIFIED = "VERIFIED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class BaselineRecord(BaseModel):
    """Tracks baseline origin, operating regime, version, and validity separately from stability."""
    baseline_id: str
    asset_id: str
    tenant_id: str
    baseline_origin: str
    operating_regime: str
    baseline_version: str = "BL-v1"
    validity_status: BaselineValidityStatus = BaselineValidityStatus.UNVERIFIED_STABILITY
    drift_status: str = "UNKNOWN"
    stable_cycles_observed: int = 0
    independently_verified: bool = False
    recorded_at: datetime = Field(default_factory=utc_now)


class ChannelReading(BaseModel):
    """Single channel observation with explicit provenance group and fault status."""
    channel: str
    value: Optional[float] = None
    unit: str
    provenance_group: str = "PLC_GATEWAY_01"
    is_fault: bool = False
    fault_code: Optional[str] = None
    corroboration_status: str = "UNCONFIRMED"  # UNCONFIRMED | CORROBORATED_SUPPORT | FAULT_EXCLUDED


class CausalObservationInput(BaseModel):
    """Causal observation unit respecting event_time, ingestion_time, and available_time."""
    observation_id: str = Field(default_factory=lambda: str(uuid4()))
    tenant_id: str
    asset_id: str
    cycle_id: int
    event_time: datetime
    ingestion_time: datetime
    available_time: datetime
    channels: List[ChannelReading]
    independent_inspection_present: bool = False
    inspection_provenance_group: Optional[str] = None
    is_simulated: bool = True


class ActionStandardRule(BaseModel):
    """Frozen versioned ActionStandard definition."""
    action: ProposedActionType
    standard_id: str
    version: str
    required_channels: List[str]
    freshness_max_cycles: int
    freshness_ttl_seconds: int = 3600
    requires_independent_inspection: bool = False
    requires_verified_baseline: bool = False
    blocks_act_on_active_alert: bool = False
    rule_source: str = "ILLUSTRATIVE_HYDRAULIC_STANDARD"


class ActionEvaluationRequest(BaseModel):
    tenant_id: str = "TEN-DEMO-YARD-01"
    asset_id: str = "EX-204"
    proposed_action: ProposedActionType
    cutoff_time: Optional[datetime] = None
    cutoff_cycle: int = 1811
    observations: List[CausalObservationInput]
    baseline: Optional[BaselineRecord] = None
    state_confidence: Optional[float] = None  # Descriptive only; cannot override missing requirements
    simulate_engine_failure: bool = False


class LaterOutcomeEvent(BaseModel):
    """Appended execution or outcome event; never alters the sealed evaluation."""
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    event_type: str  # EXECUTION_CONFIRMED | OUTCOME_OBSERVED
    detail: str
    recorded_by: str
    recorded_at: datetime = Field(default_factory=utc_now)


class DecisionRecord8Field(BaseModel):
    """
    Canonical 8-Semantic-Field Lotew Decision Record + Metadata + SHA-256 Chain.
    """
    evaluation_id: str = Field(default_factory=lambda: f"EVAL-{uuid4().hex[:12].upper()}")
    record_id: str
    tenant_id: str
    asset_id: str
    cutoff_cycle: int
    evaluated_at: datetime = Field(default_factory=utc_now)
    engine_version: str = "lotew-core-2.0.0-realigned"

    # 8 Semantic Fields
    proposed_action: str
    evidence_available: List[str]
    missing_evidence: List[str]
    required_standard: str
    verdict: AuthorityVerdict
    rationale: str
    decision_owner: Dict[str, str]  # {"lotew_evaluator": ..., "operational_owner": ...}
    later_outcome: str = "UNKNOWN"

    # Authority & Safety Metadata
    what_would_change_this: str
    does_not_authorize_operation: bool = True
    independent_sources_count: int = 0
    excluded_fault_channels: List[str] = Field(default_factory=list)
    linked_events: List[LaterOutcomeEvent] = Field(default_factory=list)

    # RFC 8785 Canonical JSON & SHA-256 Chain
    canonical_data_sha256: str
    previous_hash: str
    block_hash: str
    block_index: int


class ChainVerificationRequest(BaseModel):
    records: List[DecisionRecord8Field]
    trusted_head_hash: Optional[str] = None


class ChainVerificationEntry(BaseModel):
    record_id: str
    block_index: int
    content_hash_match: bool
    chain_link_match: bool
    status: str


class ChainVerificationResponse(BaseModel):
    verified: bool
    head_match: bool
    reason: str
    entries: List[ChainVerificationEntry]

