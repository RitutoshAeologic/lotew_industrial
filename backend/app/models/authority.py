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
    # MetroPT-3 Compressor Action Standards (Primary MVP)
    INSPECT_COMPRESSOR = "INSPECT_COMPRESSOR"
    CONTINUE_OPERATION = "CONTINUE_OPERATION"
    POST_REPAIR_RESTART = "POST_REPAIR_RESTART"
    ISOLATE_OR_REPAIR = "ISOLATE_OR_REPAIR"
    # Legacy Hydraulic Action Standards (Preserved for deferred compatibility & A01-A10 unit tests)
    INSPECT_PUMP = "INSPECT_PUMP"
    REPLACE_PUMP = "REPLACE_PUMP"


class BaselineValidityStatus(str, Enum):
    UNVERIFIED_STABILITY = "UNVERIFIED_STABILITY"
    VERIFIED = "VERIFIED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class BaselineRecord(BaseModel):
    """Tracks baseline origin, operating regime, version, and Two-Stage maturation separately from stability."""
    baseline_id: str
    asset_id: str
    tenant_id: str
    profile_id: str = "metropt3_air_compressor"
    baseline_origin: str
    operating_regime: str
    baseline_version: str = "BL-v1"
    validity_status: BaselineValidityStatus = BaselineValidityStatus.UNVERIFIED_STABILITY
    drift_status: str = "UNKNOWN"
    stable_cycles_observed: int = 0
    clean_active_windows: int = 0
    required_active_windows: int = 6
    intervention_documented: bool = False
    intervention_reference: Optional[str] = None
    inspection_requirements_satisfied: bool = False
    independently_verified: bool = False
    signoff_actor: Optional[str] = None
    signoff_at: Optional[datetime] = None
    signoff_is_simulated: bool = False
    maturation_stage: str = "NOT_STARTED"
    reference_channels: Optional[Dict[str, float]] = None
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
    """Causal observation unit respecting documented_time, event_time, ingestion_time, and available_time."""
    observation_id: str = Field(default_factory=lambda: str(uuid4()))
    tenant_id: str
    asset_id: str
    profile_id: Optional[str] = None
    operating_context: Optional[str] = None
    cycle_id: int
    documented_time: Optional[datetime] = None
    event_time: datetime
    ingestion_time: datetime
    available_time: datetime
    channels: List[ChannelReading]
    independent_inspection_present: bool = False
    inspection_provenance_group: Optional[str] = None
    is_simulated: bool = True


class ActionStandardRule(BaseModel):
    """Versioned ActionStandard definition supporting dataset-specific rule thresholds."""
    action: ProposedActionType
    standard_id: str
    version: str
    profile_id: str = "metropt3_air_compressor"
    provisional_status: str = "PROVISIONAL_ILLUSTRATIVE"
    required_channels: List[str]
    freshness_max_cycles: int
    freshness_ttl_seconds: int = 900
    requires_independent_inspection: bool = False
    requires_verified_baseline: bool = False
    blocks_act_on_active_alert: bool = False
    evaluation_rules: Dict[str, Any] = Field(default_factory=dict)
    rule_source: str = "PROVISIONAL_ILLUSTRATIVE"


class ActionEvaluationRequest(BaseModel):
    tenant_id: str = "metro_porto"
    asset_id: str = "APU-TRN-01"
    profile_id: Optional[str] = None
    proposed_action: ProposedActionType
    cutoff_time: Optional[datetime] = None
    cutoff_cycle: int = 1
    ttl_seconds: Optional[int] = None
    observations: List[CausalObservationInput]
    baseline: Optional[BaselineRecord] = None
    state_confidence: Optional[float] = None  # Descriptive only; cannot override missing requirements
    active_maintenance_hold: bool = False
    maintenance_hold_reason: Optional[str] = None
    maintenance_hold_is_simulated: bool = False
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

    # Universal Dataset Profile, Context & Append-Only TTL Expiry Metadata
    profile_id: str = "metropt3_air_compressor"
    operating_context: Optional[str] = None
    documented_time: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    supersedes_decision_id: Optional[str] = None
    superseded_by_expiry: bool = False
    provisional_status: str = "PROVISIONAL_ILLUSTRATIVE"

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

