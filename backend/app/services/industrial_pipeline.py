"""
Complete 8-Stage Industrial Pipeline (Fusion Quality Gate -> Cleanup -> Backbone -> Industrial SPIN -> Authority).
Implements LOTEW INDUSTRIAL.docx architecture aligned with Marcelo Neves's realignment rules (A01-A10):
- Quality Gate bifurcated routing (Gateway drop vs rejected_artifacts) + channel-level preservation + conflicting duplicate detection
- Cleanup audit + raw_transition_evidence survival
- Append-only BackboneEvent linked list + TransitionRecord + BaselineVersion (stability != verified health)
- Industrial SPIN (Integrity, TransitionPlausibility, TemporalConsistency, CrossSourceConsistency with provenance_group)
- Descriptive MeasuredStateComposer -> feeds AuthorityEngine (never overrides ActionStandard)
"""

from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from pydantic import BaseModel, Field

from ..core.config import get_settings
from ..core.database import DatabaseService
from ..models.authority import (
    ActionEvaluationRequest,
    BaselineRecord,
    BaselineValidityStatus,
    CausalObservationInput,
    ChannelReading,
    DecisionRecord8Field,
    LaterOutcomeEvent,
    ProposedActionType,
    AuthorityVerdict,
)
from .authority_engine import AuthorityEngine, evaluate_baseline_validity
from .supabase_store import get_supabase_workspace_client

PLC_FAULT_CODES = {-999.0, 9999.0, -32768.0}


class QualityGateResult(BaseModel):
    status: str  # ACCEPTED | PARTIAL_CHANNEL_FAULT | REJECTED_CORRUPT | DUPLICATE_IDEMPOTENT | CONFLICTING_DUPLICATE | GATEWAY_DROP_400 | GATEWAY_DROP_422
    http_status: int
    db_table: Optional[str]  # accepted_artifacts | rejected_artifacts | None (Gateway drop)
    usable_channels: List[ChannelReading] = Field(default_factory=list)
    fault_channels: List[str] = Field(default_factory=list)
    reason: str
    payload_sha256: str


class CleanupAuditRecord(BaseModel):
    audit_id: str = Field(default_factory=lambda: f"CLN-{uuid4().hex[:8].upper()}")
    cycle_id: int
    clamped_channels: List[str] = Field(default_factory=list)
    clamped_details: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    raw_transition_preserved: bool = True
    raw_deltas: Dict[str, float] = Field(default_factory=dict)


class SignalArtifactRecord(BaseModel):
    artifact_id: str = Field(default_factory=lambda: f"SIG-{uuid4().hex[:8].upper()}")
    tenant_id: str
    asset_id: str
    profile_id: Optional[str] = "metropt3_air_compressor"
    cycle_id: int
    operating_context: Optional[str] = None
    event_time: datetime
    ingestion_time: Optional[datetime] = None
    available_time: datetime
    measurements: Dict[str, float] = Field(default_factory=dict)
    usable_channels: List[ChannelReading] = Field(default_factory=list)
    fault_channels: List[str] = Field(default_factory=list)
    cleanup_audit_ref: Optional[str] = None
    cleanup_summary: Dict[str, Any] = Field(default_factory=dict)
    raw_deltas: Dict[str, float] = Field(default_factory=dict)
    raw_transition_preserved: bool = True
    baseline_ref: Optional[str] = None
    baseline_status: str = "UNVERIFIED_STABILITY"
    baseline_context: Optional[Dict[str, float]] = None
    quality_status: str = "ACCEPTED"
    payload_sha256: str


class BackboneEventRecord(BaseModel):
    event_id: str
    prev_event_id: Optional[str] = None
    artifact_id: Optional[str] = None
    baseline_ref: Optional[str] = None
    tenant_id: str
    asset_id: str
    cycle_id: int
    event_time: datetime
    available_time: datetime
    measurements: Dict[str, float]


class TransitionRecordModel(BaseModel):
    transition_id: str = Field(default_factory=lambda: f"TRN-{uuid4().hex[:8].upper()}")
    from_cycle: Optional[int]
    to_cycle: int
    delta_vs_previous: Dict[str, float]
    slew_rate_per_sec: Dict[str, float]
    artifact_id: Optional[str] = None
    prev_record_id: Optional[str] = None
    tenant_id: Optional[str] = None
    asset_id: Optional[str] = None


class SpinEvaluatorOutput(BaseModel):
    evaluator: str
    status: str  # PASS | WARN | FAIL
    reason: str


class IndustrialSpinResult(BaseModel):
    measured_state: str  # STABLE | STRAIN_LIKE | VOLATILE | INCONSISTENT | INSUFFICIENT_EVIDENCE
    state_confidence: float  # Descriptive only; cannot override ActionStandard
    independent_sources_count: int
    evaluator_outputs: List[SpinEvaluatorOutput]


class EndToEndPipelineResponse(BaseModel):
    quality_gate: QualityGateResult
    cleanup_audit: Optional[CleanupAuditRecord] = None
    signal_artifact: Optional[SignalArtifactRecord] = None
    backbone_event: Optional[BackboneEventRecord] = None
    transition_record: Optional[TransitionRecordModel] = None
    baseline: BaselineRecord
    spin_result: Optional[IndustrialSpinResult] = None
    decision_record: DecisionRecord8Field


class IndustrialPipelineService:
    """In-memory / deterministic 8-stage pipeline orchestrator for end-to-end verification and API execution."""

    def __init__(self):
        self.authority_engine = AuthorityEngine()
        self._sb = DatabaseService()._supabase_client
        self.accepted_artifacts: Dict[str, QualityGateResult] = {}
        self.rejected_artifacts: List[Dict[str, Any]] = []
        self.signal_artifacts: List[SignalArtifactRecord] = []
        self.backbone_events: List[BackboneEventRecord] = []
        self.transition_records: List[TransitionRecordModel] = []
        self.isolated_outcomes: Dict[str, List[LaterOutcomeEvent]] = {}
        self.sealed_records: Dict[str, DecisionRecord8Field] = {}
        self.baselines: Dict[str, BaselineRecord] = {
            "BL-APU01-v1": BaselineRecord(
                baseline_id="BL-APU01-v1",
                asset_id="APU-TRN-01",
                tenant_id="metro_porto",
                profile_id="metropt3_air_compressor",
                baseline_origin="Commissioning Handover (MetroPT-3 Healthy Feb 2020)",
                operating_regime="LOADED (COMP=0) & UNLOADED (COMP=1) Reference Envelope",
                baseline_version="BL-v1",
                validity_status=BaselineValidityStatus.VERIFIED,
                drift_status="STABLE",
                stable_cycles_observed=24,
                clean_active_windows=24,
                required_active_windows=6,
                independently_verified=True,
                signoff_actor="chief.engineer@metro-porto.example.test",
                signoff_at=datetime(2020, 2, 1, 8, 0, 0, tzinfo=timezone.utc),
                maturation_stage="STAGE_2_VERIFIED",
            ),
            "BL-APU01-v2": BaselineRecord(
                baseline_id="BL-APU01-v2",
                asset_id="APU-TRN-01",
                tenant_id="metro_porto",
                profile_id="metropt3_air_compressor",
                baseline_origin="Post-Repair Re-Baselining (Jun 8, 2020 Maintenance Candidate)",
                operating_regime="Pending Review: Intervention Documented + 6 Clean Windows (30 min) + Inspection + Sign-Off",
                baseline_version="BL-v2",
                validity_status=BaselineValidityStatus.UNVERIFIED_STABILITY,
                drift_status="RECOVERED",
                stable_cycles_observed=3,
                clean_active_windows=3,
                required_active_windows=6,
                intervention_documented=True,
                intervention_reference="Jun 8, 2020 16:00 UTC maintenance intervention",
                inspection_requirements_satisfied=True,
                independently_verified=False,
                signoff_actor=None,
                signoff_at=None,
                signoff_is_simulated=False,
                maturation_stage="STAGE_1_COLLECTING_WINDOWS",
            ),
        }
        self._seed_action_standards_db()
        self._last_block_hash: str = self.authority_engine.genesis_hash
        self._next_block_index: int = 1
        if get_settings().SEED_DEMO_DATA:
            self._seed_initial_records()
        self.sync_from_database()

    def sync_from_database(self) -> None:
        """
        Hydrates sealed decisions, baselines, and linked outcome events from Supabase
        so multiple backend workers share PostgreSQL as the single source of truth.
        """
        sb = get_supabase_workspace_client()
        if sb.connected:
            rows = sb.fetch_decisions(limit=300) or []
            for row in rows:
                rid = row.get("record_id")
                if not rid or rid in self.sealed_records:
                    continue
                scm = row.get("spin_cost_matrix") if isinstance(row.get("spin_cost_matrix"), dict) else {}
                esj = row.get("evidence_state_json") if isinstance(row.get("evidence_state_json"), dict) else {}
                try:
                    raw_verdict = str(row.get("verdict") or "GET_MORE_EVIDENCE").strip().upper().replace(" ", "_")
                    verdict_enum = AuthorityVerdict(raw_verdict)
                    rec = DecisionRecord8Field(
                        record_id=rid,
                        tenant_id=str(row.get("tenant_id") or "metro_porto"),
                        asset_id=str(row.get("asset_id") or "APU-TRN-01"),
                        profile_id="uci_hydraulic_test_bench" if str(row.get("component_id")) == "system" else "metropt3_air_compressor",
                        operating_context=row.get("operating_context"),
                        proposed_action=str(row.get("action_requested") or "CONTINUE_OPERATION"),
                        evidence_available=list(esj.get("evidence_available") or []),
                        missing_evidence=list(esj.get("missing_evidence") or []),
                        required_standard=scm.get("required_standard") or {},
                        verdict=verdict_enum,
                        rationale=str(row.get("rationale_summary") or ""),
                        decision_owner=scm.get("decision_owner") or {},
                        later_outcome=str(esj.get("later_outcome") or "UNKNOWN"),
                        what_would_change_this=list(scm.get("what_would_change_this") or []),
                        cutoff_cycle=int(scm.get("cutoff_cycle") or 0),
                        documented_time=row.get("documented_time"),
                        expires_at=row.get("expires_at"),
                        supersedes_decision_id=row.get("supersedes_decision_id"),
                        canonical_data_sha256=str(scm.get("canonical_data_sha256") or ""),
                        previous_hash=str(scm.get("previous_hash") or self.authority_engine.genesis_hash),
                        block_hash=str(scm.get("block_hash") or ""),
                        block_index=int(scm.get("block_index") or self._next_block_index),
                        evaluated_at=row.get("decided_at") or datetime.now(timezone.utc),
                    )
                    self.sealed_records[rid] = rec
                    if rec.block_hash:
                        self._last_block_hash = rec.block_hash
                    if rec.block_index >= self._next_block_index:
                        self._next_block_index = rec.block_index + 1
                except Exception:
                    continue
            bl_rows = sb.fetch_baseline_versions() or []
            for row in bl_rows:
                bid = str(row.get("baseline_id") or "")
                if not bid:
                    continue
                if bid not in self.baselines and not (bid.endswith("-v1") or bid.endswith("-v2")):
                    continue
                rep = row.get("representation") if isinstance(row.get("representation"), dict) else {}
                try:
                    raw_signoff_at = rep.get("signoff_at")
                    signoff_dt = (
                        datetime.fromisoformat(str(raw_signoff_at).replace("Z", "+00:00"))
                        if raw_signoff_at
                        else None
                    )
                    clean_windows = int(rep.get("clean_active_windows") or row.get("stable_cycles_observed") or 0)
                    req_windows = int(rep.get("required_active_windows") or 6)
                    self.baselines[bid] = BaselineRecord(
                        baseline_id=bid,
                        asset_id=str(row.get("asset_id") or "APU-TRN-01"),
                        tenant_id=str(row.get("tenant_id") or "metro_porto"),
                        profile_id=str(rep.get("profile_id") or "metropt3_air_compressor"),
                        baseline_origin=str(row.get("baseline_origin") or "Commissioning Handover"),
                        operating_regime=str(row.get("operating_regime") or "LOADED Reference Envelope"),
                        baseline_version=str(row.get("baseline_version") or "BL-v2"),
                        validity_status=BaselineValidityStatus(str(row.get("validity_status") or "UNVERIFIED_STABILITY")),
                        drift_status=str(row.get("drift_status") or "UNKNOWN"),
                        stable_cycles_observed=clean_windows,
                        clean_active_windows=clean_windows,
                        required_active_windows=req_windows,
                        intervention_documented=bool(rep.get("intervention_documented", bid.endswith("-v2") or bid.endswith("-v1"))),
                        intervention_reference=rep.get("intervention_reference"),
                        inspection_requirements_satisfied=bool(rep.get("inspection_requirements_satisfied", bid.endswith("-v2") or bid.endswith("-v1"))),
                        independently_verified=bool(row.get("independently_verified", False)),
                        signoff_actor=rep.get("signoff_actor"),
                        signoff_at=signoff_dt,
                        signoff_is_simulated=bool(rep.get("signoff_is_simulated", False)),
                        maturation_stage=str(rep.get("maturation_stage") or row.get("maturity_status") or "STAGE_1_COLLECTING_WINDOWS"),
                    )
                except Exception:
                    continue
            try:
                bb_rows = sb._table("industrial", "backbone_events").select("*").order("created_at", desc=False).limit(500).execute().data or []
                existing_bb_ids = {ev.event_id for ev in self.backbone_events}
                for row in bb_rows:
                    eid = str(row.get("event_id") or "")
                    if not eid or eid in existing_bb_ids:
                        continue
                    ev_dt = datetime.fromisoformat(str(row["event_time"]).replace("Z", "+00:00"))
                    av_dt = datetime.fromisoformat(str(row["available_time"]).replace("Z", "+00:00"))
                    self.backbone_events.append(
                        BackboneEventRecord(
                            event_id=eid,
                            prev_event_id=row.get("prev_event_id"),
                            artifact_id=row.get("artifact_id"),
                            baseline_ref=row.get("baseline_ref"),
                            tenant_id=str(row.get("tenant_id") or ""),
                            asset_id=str(row.get("asset_id") or ""),
                            cycle_id=int(row.get("cycle_id") or 0),
                            event_time=ev_dt,
                            available_time=av_dt,
                            measurements=dict(row.get("measurements") or {}),
                        )
                    )
                    existing_bb_ids.add(eid)
            except Exception:
                pass
            try:
                bb_scope_by_id = {ev.event_id: (ev.tenant_id, ev.asset_id) for ev in self.backbone_events}
                tr_rows = sb._table("industrial", "transition_records").select("*").order("created_at", desc=False).limit(500).execute().data or []
                existing_tr_ids = {tr.transition_id for tr in self.transition_records}
                for row in tr_rows:
                    tid = str(row.get("transition_id") or "")
                    if not tid or tid in existing_tr_ids:
                        continue
                    scope = bb_scope_by_id.get(str(row.get("backbone_event_id") or ""), (None, None))
                    self.transition_records.append(
                        TransitionRecordModel(
                            transition_id=tid,
                            from_cycle=row.get("from_cycle"),
                            to_cycle=int(row.get("to_cycle") or 0),
                            delta_vs_previous=dict(row.get("delta_vs_previous") or {}),
                            slew_rate_per_sec=dict(row.get("slew_rate_per_sec") or {}),
                            artifact_id=row.get("artifact_id"),
                            prev_record_id=row.get("prev_record_id"),
                            tenant_id=scope[0],
                            asset_id=scope[1],
                        )
                    )
                    existing_tr_ids.add(tid)
            except Exception:
                pass
        self._hydrate_linked_events_from_supabase()

    def _hydrate_linked_events_from_supabase(self) -> None:
        sb = get_supabase_workspace_client()
        events = sb.fetch_linked_events() or []
        for ev in events:
            rec_id = ev.get("record_id")
            if rec_id in self.sealed_records:
                rec = self.sealed_records[rec_id]
                if not any(le.event_id == ev.get("event_id") for le in rec.linked_events):
                    le = LaterOutcomeEvent(
                        event_id=ev["event_id"],
                        event_type=ev["event_type"],
                        detail=ev["detail"],
                        recorded_by=ev["recorded_by"],
                    )
                    rec.linked_events.append(le)
                    rec.later_outcome = f"{le.event_type}: {le.detail}"

    def _sb_write(self, table: str, payload: Dict[str, Any], upsert: bool = False) -> None:
        """Best-effort non-blocking write to Supabase industrial schema."""
        if not self._sb:
            return
        try:
            q = self._sb.schema("industrial").table(table)
            if upsert:
                q.upsert(payload).execute()
            else:
                q.insert(payload).execute()
        except Exception:
            pass

    def _persist_decision_safe(self, rec: DecisionRecord8Field) -> None:
        """Append-only INSERT of a sealed DecisionRecord (never mutates existing rows)."""
        if not self._sb:
            return
        base_payload = {
            "tenant_id": rec.tenant_id,
            "asset_id": rec.asset_id,
            "component_id": "compressor" if rec.profile_id == "metropt3_air_compressor" else "system",
            "action_requested": rec.proposed_action,
            "verdict": rec.verdict.value,
            "why_code": (rec.missing_evidence[0][:64] if rec.missing_evidence else rec.verdict.value),
            "evidence_ids": [],
            "spin_cost_matrix": {
                "record_id": rec.record_id,
                "cutoff_cycle": rec.cutoff_cycle,
                "required_standard": rec.required_standard,
                "decision_owner": rec.decision_owner,
                "what_would_change_this": rec.what_would_change_this,
                "canonical_data_sha256": rec.canonical_data_sha256,
                "previous_hash": rec.previous_hash,
                "block_hash": rec.block_hash,
                "block_index": rec.block_index,
            },
            "rationale_summary": rec.rationale,
            "decided_at": rec.evaluated_at.isoformat(),
            "decided_by": rec.decision_owner.get("lotew_evaluator", "lotew-core"),
        }
        try:
            self._sb.schema("industrial").table("decisions").insert({
                **base_payload,
                "record_id": rec.record_id,
                "documented_time": rec.documented_time.isoformat() if rec.documented_time else None,
                "expires_at": rec.expires_at.isoformat() if rec.expires_at else None,
                "operating_context": rec.operating_context,
                "supersedes_decision_id": rec.supersedes_decision_id,
                "evidence_state_json": {
                    "evidence_available": rec.evidence_available,
                    "missing_evidence": rec.missing_evidence,
                    "later_outcome": rec.later_outcome,
                },
            }).execute()
        except Exception:
            try:
                self._sb.schema("industrial").table("decisions").insert(base_payload).execute()
            except Exception:
                pass

    def _seed_action_standards_db(self) -> None:
        from .authority_engine import FROZEN_ACTION_STANDARDS
        for act, std in FROZEN_ACTION_STANDARDS.items():
            if std.profile_id != "metropt3_air_compressor":
                continue
            self._sb_write(
                "action_standards",
                {
                    "standard_id": std.standard_id,
                    "version": std.version,
                    "proposed_action": act.value,
                    "required_channels": std.required_channels,
                    "freshness_max_cycles": std.freshness_max_cycles,
                    "freshness_ttl_seconds": std.freshness_ttl_seconds,
                    "requires_independent_inspection": std.requires_independent_inspection,
                    "requires_verified_baseline": std.requires_verified_baseline,
                    "rule_source": std.rule_source,
                },
                upsert=True,
            )

    def _seed_initial_records(self) -> None:
        """Pre-seed initial MetroPT-3 records so GET /records and POST /records/{id}/outcomes work immediately."""
        from datetime import timedelta
        anchor = datetime(2020, 4, 18, 9, 0, 0, tzinfo=timezone.utc)
        obs_apr18 = CausalObservationInput(
            tenant_id="metro_porto",
            asset_id="APU-TRN-01",
            profile_id="metropt3_air_compressor",
            operating_context="LOADED",
            cycle_id=4,
            event_time=anchor,
            ingestion_time=anchor + timedelta(seconds=2),
            available_time=anchor + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=7.22, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="TP3", value=8.65, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="DV_pressure", value=2.04, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_temperature", value=76.4, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Motor_current", value=5.72, unit="A", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
        )
        v1_baseline = self.baselines["BL-APU01-v1"]
        for act in (
            ProposedActionType.INSPECT_COMPRESSOR,
            ProposedActionType.CONTINUE_OPERATION,
            ProposedActionType.POST_REPAIR_RESTART,
            ProposedActionType.ISOLATE_OR_REPAIR,
        ):
            rec = self.authority_engine.evaluate(
                ActionEvaluationRequest(
                    tenant_id="metro_porto",
                    asset_id="APU-TRN-01",
                    profile_id="metropt3_air_compressor",
                    proposed_action=act,
                    cutoff_time=anchor + timedelta(seconds=10),
                    cutoff_cycle=4,
                    observations=[obs_apr18],
                    baseline=self.baselines["BL-APU01-v2"] if act == ProposedActionType.POST_REPAIR_RESTART else v1_baseline,
                ),
                previous_hash=self._last_block_hash,
                block_index=self._next_block_index,
                record_id=f"DR-APUTRN01-APR18-{act.value[:4]}",
            )
            self._last_block_hash = rec.block_hash
            self._next_block_index += 1
            self.sealed_records[rec.record_id] = rec

    def _persist_baseline_record(self, bl: BaselineRecord, target_id: Optional[str] = None) -> None:
        """Persists canonical or cycle-scoped baseline state inside industrial.baseline_versions.representation."""
        self._sb_write(
            "baseline_versions",
            {
                "baseline_id": target_id or bl.baseline_id,
                "tenant_id": bl.tenant_id,
                "asset_id": bl.asset_id,
                "baseline_origin": bl.baseline_origin,
                "operating_regime": bl.operating_regime,
                "baseline_version": bl.baseline_version,
                "maturity_status": bl.maturation_stage,
                "validity_status": bl.validity_status.value,
                "drift_status": bl.drift_status,
                "stable_cycles_observed": bl.clean_active_windows,
                "independently_verified": bl.independently_verified,
                "representation": {
                    "profile_id": bl.profile_id,
                    "clean_active_windows": bl.clean_active_windows,
                    "required_active_windows": bl.required_active_windows,
                    "intervention_documented": bl.intervention_documented,
                    "intervention_reference": bl.intervention_reference,
                    "inspection_requirements_satisfied": bl.inspection_requirements_satisfied,
                    "signoff_actor": bl.signoff_actor,
                    "signoff_at": bl.signoff_at.isoformat() if bl.signoff_at else None,
                    "signoff_is_simulated": bl.signoff_is_simulated,
                    "maturation_stage": bl.maturation_stage,
                },
            },
            upsert=True,
        )

    def verify_baseline_v2_signoff(
        self,
        asset_id: str,
        baseline_id: str = "BL-APU01-v2",
        verifier_id: str = "admin@lotew.io",
        approve: bool = True,
        is_simulated: bool = False,
        intervention_documented: Optional[bool] = None,
        intervention_reference: Optional[str] = None,
        inspection_requirements_satisfied: Optional[bool] = None,
    ) -> BaselineRecord:
        """
        Executes authorized technical sign-off for post-repair Baseline v2.
        Requires all 4 client conditions (intervention documented, >=6 clean active LOADED
        windows / 30 min, inspection requirements satisfied, authorized technical sign-off) before VERIFIED.
        """
        bl = self.baselines.get(baseline_id)
        if bl is None:
            bl = BaselineRecord(
                baseline_id=baseline_id,
                asset_id=asset_id,
                tenant_id="metro_porto",
                profile_id="metropt3_air_compressor",
                baseline_origin="Post-Repair Re-Baselining (Jun 8, 2020 Maintenance Candidate)",
                operating_regime="Pending Review: Intervention Documented + 6 Clean Windows (30 min) + Inspection + Sign-Off",
                baseline_version="BL-v2",
                clean_active_windows=3,
                required_active_windows=6,
                intervention_documented=True,
                intervention_reference="Jun 8, 2020 16:00 UTC maintenance intervention",
                inspection_requirements_satisfied=True,
                independently_verified=False,
                signoff_is_simulated=False,
                maturation_stage="STAGE_1_COLLECTING_WINDOWS",
            )
        updated = bl.model_copy(deep=True)
        if intervention_documented is not None:
            updated.intervention_documented = intervention_documented
        if intervention_reference is not None:
            updated.intervention_reference = intervention_reference
        if inspection_requirements_satisfied is not None:
            updated.inspection_requirements_satisfied = inspection_requirements_satisfied
        updated.signoff_is_simulated = is_simulated
        if approve:
            updated.independently_verified = True
            updated.signoff_actor = verifier_id
            updated.signoff_at = datetime.now(timezone.utc)
            checked = evaluate_baseline_validity(updated)
        else:
            updated.independently_verified = False
            updated.signoff_actor = verifier_id
            updated.signoff_at = datetime.now(timezone.utc)
            updated.validity_status = BaselineValidityStatus.REVIEW_REQUIRED
            updated.maturation_stage = "STAGE_2_REVIEW_REQUIRED"
            checked = updated
        self.baselines[baseline_id] = checked
        self._persist_baseline_record(checked)
        return checked

    def evaluate_and_seal(self, req: ActionEvaluationRequest, record_id: Optional[str] = None) -> DecisionRecord8Field:
        """Evaluates and appends sequentially to the immutable sealed record chain (never overwrites)."""
        if record_id and record_id in self.sealed_records:
            raise ValueError(f"Decision record '{record_id}' is immutable and cannot be overwritten.")
        candidate_id = record_id or f"DR-{req.asset_id}-{req.proposed_action.value[:4]}-{req.cutoff_cycle}"
        if candidate_id in self.sealed_records:
            candidate_id = f"{candidate_id}-{self._next_block_index}"
        rec = self.authority_engine.evaluate(
            req,
            previous_hash=self._last_block_hash,
            block_index=self._next_block_index,
            record_id=candidate_id,
        )
        self._last_block_hash = rec.block_hash
        self._next_block_index += 1
        self.sealed_records[rec.record_id] = rec
        self._persist_decision_safe(rec)
        return rec

    def _payload_hash(self, tenant_id: str, asset_id: str, cycle_id: int, channels: List[ChannelReading]) -> str:
        raw = json.dumps(
            {
                "tenant_id": tenant_id,
                "asset_id": asset_id,
                "cycle_id": cycle_id,
                "channels": [c.model_dump(mode="json") for c in channels],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def run_quality_gate(
        self,
        tenant_id: str,
        asset_id: str,
        cycle_id: int,
        event_time: datetime,
        channels: List[ChannelReading],
        last_event_time: Optional[datetime] = None,
    ) -> QualityGateResult:
        """
        Stage 1 Quality Gate:
        - Missing tenant/asset -> 400 Gateway Drop (no DB write)
        - Non-monotonic timestamp -> 422 Gateway Drop (no DB write)
        - Duplicate identical -> idempotent; conflicting duplicate -> flagged (409)
        - PLC fault codes (-999.0, NaN, Inf) -> logged to rejected_artifacts, while preserving usable channels (A02)
        """
        p_hash = self._payload_hash(tenant_id, asset_id, cycle_id, channels)
        if not tenant_id or not asset_id:
            return QualityGateResult(
                status="GATEWAY_DROP_400",
                http_status=400,
                db_table=None,
                reason="Missing tenant_id or asset_id; dropped at gateway.",
                payload_sha256=p_hash,
            )

        if last_event_time is not None and event_time < last_event_time:
            return QualityGateResult(
                status="GATEWAY_DROP_422",
                http_status=422,
                db_table=None,
                reason="Non-monotonic event_time; dropped at gateway without writing to rejected_artifacts.",
                payload_sha256=p_hash,
            )

        dedup_key = f"{tenant_id}:{asset_id}:{cycle_id}"
        if dedup_key in self.accepted_artifacts:
            prev = self.accepted_artifacts[dedup_key]
            if prev.payload_sha256 == p_hash:
                return QualityGateResult(
                    status="DUPLICATE_IDEMPOTENT",
                    http_status=200,
                    db_table="accepted_artifacts",
                    usable_channels=prev.usable_channels,
                    fault_channels=prev.fault_channels,
                    reason="Identical retry detected; idempotent cache hit.",
                    payload_sha256=p_hash,
                )
            return QualityGateResult(
                status="CONFLICTING_DUPLICATE",
                http_status=409,
                db_table=None,
                reason="Conflicting payload received for already-processed cycle_id; flagged at gateway with no DB write.",
                payload_sha256=p_hash,
            )

        usable: List[ChannelReading] = []
        faults: List[str] = []
        for ch in channels:
            val = ch.value
            is_bad = (
                ch.is_fault
                or val is None
                or (isinstance(val, float) and (math.isnan(val) or math.isinf(val)))
                or val in PLC_FAULT_CODES
            )
            if is_bad:
                fault_code = ch.fault_code or (str(val) if val is not None else "NULL")
                faults.append(f"{ch.channel}({fault_code})")
                usable.append(ch.model_copy(update={"is_fault": True, "value": None, "fault_code": fault_code}))
            else:
                usable.append(ch)

        if faults:
            rej_row = {
                "tenant_id": tenant_id,
                "asset_id": asset_id,
                "cycle_id": cycle_id,
                "rejection_reason": "PLC_CHANNEL_FAULT_OR_NAN",
                "fault_channels": faults,
                "raw_payload": {"channels": [c.model_dump(mode="json") for c in channels]},
                "payload_sha256": p_hash,
            }
            self.rejected_artifacts.append(rej_row)
            self._sb_write("rejected_artifacts", rej_row)

        non_fault_count = sum(1 for c in usable if not c.is_fault)
        if non_fault_count == 0:
            return QualityGateResult(
                status="REJECTED_CORRUPT",
                http_status=422,
                db_table="rejected_artifacts",
                usable_channels=usable,
                fault_channels=faults,
                reason="All channels corrupted; stored in rejected_artifacts.",
                payload_sha256=p_hash,
            )

        status = "PARTIAL_CHANNEL_FAULT" if faults else "ACCEPTED"
        res = QualityGateResult(
            status=status,
            http_status=200,
            db_table="accepted_artifacts",
            usable_channels=usable,
            fault_channels=faults,
            reason="Accepted with partial channel fault preservation." if faults else "All channels passed quality gate.",
            payload_sha256=p_hash,
        )
        self.accepted_artifacts[dedup_key] = res
        self._sb_write(
            "accepted_artifacts",
            {
                "tenant_id": tenant_id,
                "asset_id": asset_id,
                "cycle_id": cycle_id,
                "payload_sha256": p_hash,
                "status": status,
                "usable_channels": [c.model_dump(mode="json") for c in usable],
            },
        )
        return res

    def run_spin(
        self,
        usable_channels: List[ChannelReading],
        fault_channels: List[str],
        transition: Optional[TransitionRecordModel],
        asset_id: Optional[str] = None,
        profile_id: Optional[str] = None,
    ) -> IndustrialSpinResult:
        """Stage 4: Industrial SPIN 4 Evaluators + Descriptive MeasuredStateComposer."""
        vals = {c.channel: c.value for c in usable_channels if not c.is_fault and c.value is not None}
        groups = {c.provenance_group for c in usable_channels if not c.is_fault and c.value is not None}

        # 1. Integrity
        integrity = SpinEvaluatorOutput(
            evaluator="IntegrityEvaluator",
            status="WARN" if fault_channels else "PASS",
            reason=f"Fault channels excluded: {fault_channels}" if fault_channels else "All channels clean.",
        )

        # 2. Transition plausibility driven strictly by per-asset DatasetProfile
        from .dataset_profile_service import get_dataset_profile_service
        resolved_profile_id = profile_id or (
            "uci_hydraulic_test_bench" if ("PS1" in vals and "TP2" not in vals) else None
        )
        prof = get_dataset_profile_service().get_profile_for_asset(
            asset_id or "",
            profile_id=resolved_profile_id,
        )
        primary_ch = (prof.chart_primary_channels[0] if prof and prof.chart_primary_channels else None) or ("TP2" if "TP2" in vals else "PS1")
        if primary_ch not in vals and vals:
            primary_ch = next(iter(vals))
        delta_val = transition.delta_vs_previous.get(primary_ch, 0.0) if transition else 0.0
        is_hydraulic = prof is not None and prof.profile_id == "uci_hydraulic_test_bench"
        implausible_limit = 120.0 if is_hydraulic else 15.0
        warn_limit = 10.0 if is_hydraulic else 2.0

        if abs(delta_val) > implausible_limit:
            trans_eval = SpinEvaluatorOutput(
                evaluator="TransitionPlausibilityEvaluator",
                status="FAIL",
                reason=f"Implausible jump {primary_ch} delta={delta_val:.2f}.",
            )
        elif abs(delta_val) >= warn_limit:
            trans_eval = SpinEvaluatorOutput(
                evaluator="TransitionPlausibilityEvaluator",
                status="WARN",
                reason=f"Abrupt but physically possible drop ({primary_ch} delta={delta_val:.2f}); uncertainty preserved.",
            )
        else:
            trans_eval = SpinEvaluatorOutput(
                evaluator="TransitionPlausibilityEvaluator",
                status="PASS",
                reason="Transition within expected physical slew rate.",
            )

        # 3. Temporal consistency
        shift_thresh = 1.0 if primary_ch == "TP2" else 5.0
        temp_eval = SpinEvaluatorOutput(
            evaluator="TemporalConsistencyEvaluator",
            status="WARN" if abs(delta_val) >= shift_thresh else "PASS",
            reason="Trajectory shift observed." if abs(delta_val) >= shift_thresh else "Trajectory stable.",
        )

        # 4. Cross-source consistency (A05: provenance_group aware)
        ps1_v = vals.get("PS1")
        fs1_v = vals.get("FS1")
        tp2_v = vals.get("TP2")
        oil_t = vals.get("Oil_temperature")
        dv_v = vals.get("DV_pressure")
        if ps1_v is not None and fs1_v is not None and ps1_v < 150.0 and fs1_v >= 19.0:
            cross_eval = SpinEvaluatorOutput(
                evaluator="CrossSourceConsistencyEvaluator",
                status="WARN",
                reason="PS1 dropped while FS1 remained flat; contradiction preserved.",
            )
        elif tp2_v is not None and dv_v is not None and tp2_v < 7.5 and dv_v > 1.0:
            cross_eval = SpinEvaluatorOutput(
                evaluator="CrossSourceConsistencyEvaluator",
                status="WARN",
                reason=f"Compressor outlet drop (TP2={tp2_v:.2f} bar) corroborated with dryer valve pressure drop (DV_pressure={dv_v:.2f} bar).",
            )
        elif len(groups) < 2:
            cross_eval = SpinEvaluatorOutput(
                evaluator="CrossSourceConsistencyEvaluator",
                status="WARN",
                reason=f"Only {len(groups)} provenance group(s); corroboration not independent.",
            )
        else:
            cross_eval = SpinEvaluatorOutput(
                evaluator="CrossSourceConsistencyEvaluator",
                status="PASS",
                reason=f"Independent corroboration across {len(groups)} provenance groups.",
            )

        # Composer (descriptive only)
        if not vals:
            state, conf = "INSUFFICIENT_EVIDENCE", 0.15
        elif trans_eval.status == "FAIL":
            state, conf = "INCONSISTENT", 0.30
        elif (ps1_v is not None and ps1_v < 150.0) or (tp2_v is not None and (tp2_v < 7.5 or (oil_t or 0.0) > 75.0 or (dv_v or 0.0) > 1.0)):
            state, conf = ("STRAIN_LIKE", 0.91 if len(groups) >= 2 else 0.72)
        else:
            state, conf = "STABLE", 0.88

        return IndustrialSpinResult(
            measured_state=state,
            state_confidence=conf,
            independent_sources_count=len(groups),
            evaluator_outputs=[integrity, trans_eval, temp_eval, cross_eval],
        )

    def _compute_baseline_context(
        self,
        obs: CausalObservationInput,
        curr_vals: Dict[str, float],
        usable_channels: List[ChannelReading],
        checked_baseline: BaselineRecord,
    ) -> Optional[Dict[str, float]]:
        """
        Computes *_relative_to_baseline ratios as descriptive enrichment on SignalArtifact.
        Guardrail 1 (Marcelo Point 4): Only computed when baseline is VERIFIED.
        Guardrail 2: Skips boolean and near-zero (< 0.1) baseline channels.
        """
        if checked_baseline.validity_status != BaselineValidityStatus.VERIFIED:
            return None

        refs: Dict[str, float] = dict(checked_baseline.reference_channels or {})
        if not refs:
            sb = get_supabase_workspace_client()
            if sb.connected:
                db_bl = sb.fetch_baseline(obs.asset_id)
                if isinstance(db_bl, dict):
                    for ch_item in db_bl.get("channels") or []:
                        if isinstance(ch_item, dict) and ch_item.get("channel") and ch_item.get("value") is not None:
                            try:
                                refs[str(ch_item["channel"])] = float(ch_item["value"])
                            except (TypeError, ValueError):
                                pass

        from .dataset_profile_service import get_dataset_profile_service
        prof = get_dataset_profile_service().get_profile_for_asset(obs.asset_id, profile_id=obs.profile_id)
        for spec in prof.channels:
            if spec.channel in refs or (spec.unit or "").lower() == "bool":
                continue
            if spec.safe_loaded and len(spec.safe_loaded) == 2:
                refs[spec.channel] = (float(spec.safe_loaded[0]) + float(spec.safe_loaded[1])) / 2.0
            elif spec.safe_min is not None and spec.safe_max is not None:
                refs[spec.channel] = (float(spec.safe_min) + float(spec.safe_max)) / 2.0

        units_by_ch = {c.channel: (c.unit or "").lower() for c in usable_channels}
        ratios: Dict[str, float] = {}
        for ch, val in curr_vals.items():
            if units_by_ch.get(ch) == "bool":
                continue
            ref_val = refs.get(ch)
            if ref_val is None or abs(float(ref_val)) < 0.1:
                continue
            ratios[f"{ch}_relative_to_baseline"] = round((float(val) - float(ref_val)) / float(ref_val), 4)
        return ratios or None

    def _get_asset_backbone_history(
        self,
        tenant_id: str,
        asset_id: str,
        limit: int = 5,
    ) -> List[BackboneEventRecord]:
        """Returns up to `limit` recent BackboneEventRecords for (tenant_id, asset_id), falling back to Supabase for multi-worker consistency."""
        mem_events = [
            ev for ev in self.backbone_events
            if ev.tenant_id == tenant_id and ev.asset_id == asset_id
        ]
        sb = get_supabase_workspace_client()
        if sb.connected:
            try:
                rows = (
                    sb._table("industrial", "backbone_events")
                    .select("*")
                    .eq("tenant_id", tenant_id)
                    .eq("asset_id", asset_id)
                    .order("cycle_id", desc=True)
                    .order("created_at", desc=True)
                    .limit(limit)
                    .execute()
                    .data
                    or []
                )
                existing_ids = {ev.event_id for ev in self.backbone_events}
                for row in reversed(rows):
                    eid = str(row.get("event_id") or "")
                    if not eid or eid in existing_ids:
                        continue
                    ev_dt = datetime.fromisoformat(str(row["event_time"]).replace("Z", "+00:00"))
                    av_dt = datetime.fromisoformat(str(row["available_time"]).replace("Z", "+00:00"))
                    rec = BackboneEventRecord(
                        event_id=eid,
                        prev_event_id=row.get("prev_event_id"),
                        artifact_id=row.get("artifact_id"),
                        baseline_ref=row.get("baseline_ref"),
                        tenant_id=str(row.get("tenant_id") or tenant_id),
                        asset_id=str(row.get("asset_id") or asset_id),
                        cycle_id=int(row.get("cycle_id") or 0),
                        event_time=ev_dt,
                        available_time=av_dt,
                        measurements=dict(row.get("measurements") or {}),
                    )
                    self.backbone_events.append(rec)
                    mem_events.append(rec)
                    existing_ids.add(eid)
                mem_events.sort(key=lambda e: (e.event_time, e.cycle_id))
            except Exception:
                pass
        return mem_events[-limit:]

    def _get_latest_transition_record(
        self,
        tenant_id: str,
        asset_id: str,
        prev_event: Optional[BackboneEventRecord],
    ) -> Optional[TransitionRecordModel]:
        """Returns the latest TransitionRecordModel for (tenant_id, asset_id), hydrating from Supabase if another worker wrote it."""
        mem_tr = next(
            (
                tr for tr in reversed(self.transition_records)
                if tr.tenant_id == tenant_id and tr.asset_id == asset_id
            ),
            None,
        )
        sb = get_supabase_workspace_client()
        if sb.connected and prev_event is not None and (mem_tr is None or mem_tr.to_cycle < prev_event.cycle_id):
            try:
                rows = (
                    sb._table("industrial", "transition_records")
                    .select("*")
                    .eq("backbone_event_id", prev_event.event_id)
                    .limit(1)
                    .execute()
                    .data
                    or []
                )
                if rows:
                    row = rows[0]
                    tid = str(row.get("transition_id") or "")
                    if tid and not any(tr.transition_id == tid for tr in self.transition_records):
                        rec = TransitionRecordModel(
                            transition_id=tid,
                            from_cycle=row.get("from_cycle"),
                            to_cycle=int(row.get("to_cycle") or 0),
                            delta_vs_previous=dict(row.get("delta_vs_previous") or {}),
                            slew_rate_per_sec=dict(row.get("slew_rate_per_sec") or {}),
                            artifact_id=row.get("artifact_id"),
                            prev_record_id=row.get("prev_record_id"),
                            tenant_id=tenant_id,
                            asset_id=asset_id,
                        )
                        self.transition_records.append(rec)
                        return rec
            except Exception:
                pass
        return mem_tr

    def execute_end_to_end(
        self,
        obs: CausalObservationInput,
        proposed_action: ProposedActionType,
        baseline: Optional[BaselineRecord] = None,
        cutoff_time: Optional[datetime] = None,
        history_observations: Optional[List[CausalObservationInput]] = None,
    ) -> EndToEndPipelineResponse:
        """Runs all 8 stages end-to-end and returns full traceable audit output."""
        asset_backbone = self._get_asset_backbone_history(obs.tenant_id, obs.asset_id, limit=5)
        prev_event = asset_backbone[-1] if asset_backbone else None
        prev_transition = self._get_latest_transition_record(obs.tenant_id, obs.asset_id, prev_event)
        qg = self.run_quality_gate(
            tenant_id=obs.tenant_id,
            asset_id=obs.asset_id,
            cycle_id=obs.cycle_id,
            event_time=obs.event_time,
            channels=obs.channels,
            last_event_time=prev_event.event_time if prev_event else None,
        )

        # Compute raw deltas against previous BackboneEvent (guard division by zero)
        raw_vals = {c.channel: c.value for c in qg.usable_channels if not c.is_fault and c.value is not None}
        deltas: Dict[str, float] = {}
        slews: Dict[str, float] = {}
        if prev_event:
            dt_sec = max((obs.event_time - prev_event.event_time).total_seconds(), 1.0)
            for k, v in raw_vals.items():
                if k in prev_event.measurements:
                    d = round(v - prev_event.measurements[k], 4)
                    deltas[k] = d
                    slews[k] = round(d / dt_sec, 6)

        # Rolling-median spike clamping on isolated transient spikes (when >=3 prior events exist for this asset)
        asset_history = asset_backbone[-5:]
        curr_vals = dict(raw_vals)
        clamped_channels: List[str] = []
        clamped_details: Dict[str, Dict[str, Any]] = {}
        if len(asset_history) >= 3:
            for ch, raw_v in raw_vals.items():
                hist_vals = [float(ev.measurements[ch]) for ev in asset_history if ch in ev.measurements]
                if len(hist_vals) < 3:
                    continue
                sorted_h = sorted(hist_vals)
                mid = len(sorted_h) // 2
                med = sorted_h[mid] if len(sorted_h) % 2 == 1 else (sorted_h[mid - 1] + sorted_h[mid]) / 2.0
                hist_spread = max(sorted_h) - min(sorted_h)
                spike_thresh = max(5.0, 0.15 * abs(med))
                if hist_spread <= spike_thresh and abs(raw_v - med) > spike_thresh:
                    cleaned_v = round(med, 4)
                    adj_delta = round(cleaned_v - raw_v, 4)
                    curr_vals[ch] = cleaned_v
                    clamped_channels.append(ch)
                    clamped_details[ch] = {
                        "field": ch,
                        "raw_value": raw_v,
                        "cleaned_value": cleaned_v,
                        "delta": adj_delta,
                        "cleanup_method": "ROLLING_MEDIAN",
                        "cleanup_reason": "SPIKE_VS_MEDIAN",
                    }

        cleanup = CleanupAuditRecord(
            cycle_id=obs.cycle_id,
            clamped_channels=clamped_channels,
            clamped_details=clamped_details,
            raw_transition_preserved=True,
            raw_deltas=deltas,
        )
        self._sb_write(
            "cleanup_audit",
            {
                "audit_id": cleanup.audit_id,
                "tenant_id": obs.tenant_id,
                "asset_id": obs.asset_id,
                "cycle_id": obs.cycle_id,
                "clamped_channels": cleanup.clamped_channels,
                "raw_transition_preserved": cleanup.raw_transition_preserved,
                "raw_deltas": cleanup.raw_deltas,
            },
            upsert=True,
        )

        checked_baseline = evaluate_baseline_validity(baseline)

        signal_artifact = None
        bb_event = None
        transition = None
        if qg.http_status in (200,) and curr_vals:
            baseline_context = self._compute_baseline_context(
                obs=obs,
                curr_vals=curr_vals,
                usable_channels=qg.usable_channels,
                checked_baseline=checked_baseline,
            )
            signal_artifact = SignalArtifactRecord(
                tenant_id=obs.tenant_id,
                asset_id=obs.asset_id,
                profile_id=obs.profile_id or "metropt3_air_compressor",
                cycle_id=obs.cycle_id,
                operating_context=obs.operating_context,
                event_time=obs.event_time,
                ingestion_time=obs.ingestion_time,
                available_time=obs.available_time,
                measurements=curr_vals,
                usable_channels=qg.usable_channels,
                fault_channels=qg.fault_channels,
                cleanup_audit_ref=cleanup.audit_id,
                cleanup_summary={
                    "cleanup_applied": bool(cleanup.clamped_channels),
                    "clamped_channels": list(cleanup.clamped_channels),
                    "clamped_details": cleanup.clamped_details,
                    "raw_transition_preserved": cleanup.raw_transition_preserved,
                    "cleanup_audit_ref": cleanup.audit_id,
                },
                raw_deltas=cleanup.raw_deltas,
                raw_transition_preserved=cleanup.raw_transition_preserved,
                baseline_ref=checked_baseline.baseline_id,
                baseline_status=checked_baseline.validity_status.value,
                baseline_context=baseline_context,
                quality_status=qg.status,
                payload_sha256=qg.payload_sha256,
            )
            self.signal_artifacts.append(signal_artifact)
            self._sb_write(
                "signal_artifacts",
                {
                    "artifact_id": signal_artifact.artifact_id,
                    "tenant_id": signal_artifact.tenant_id,
                    "asset_id": signal_artifact.asset_id,
                    "profile_id": signal_artifact.profile_id,
                    "cycle_id": signal_artifact.cycle_id,
                    "operating_context": signal_artifact.operating_context,
                    "event_time": signal_artifact.event_time.isoformat(),
                    "ingestion_time": signal_artifact.ingestion_time.isoformat() if signal_artifact.ingestion_time else None,
                    "available_time": signal_artifact.available_time.isoformat(),
                    "measurements": signal_artifact.measurements,
                    "usable_channels": [c.model_dump(mode="json") for c in signal_artifact.usable_channels],
                    "fault_channels": signal_artifact.fault_channels,
                    "cleanup_audit_ref": signal_artifact.cleanup_audit_ref,
                    "cleanup_summary": signal_artifact.cleanup_summary,
                    "raw_deltas": signal_artifact.raw_deltas,
                    "raw_transition_preserved": signal_artifact.raw_transition_preserved,
                    "baseline_ref": signal_artifact.baseline_ref,
                    "baseline_status": signal_artifact.baseline_status,
                    "baseline_context": signal_artifact.baseline_context,
                    "quality_status": signal_artifact.quality_status,
                    "payload_sha256": signal_artifact.payload_sha256,
                },
                upsert=True,
            )
            bb_event = BackboneEventRecord(
                event_id=f"BB-{obs.asset_id}-{obs.cycle_id}-{uuid4().hex[:6]}",
                prev_event_id=prev_event.event_id if prev_event else None,
                artifact_id=signal_artifact.artifact_id,
                baseline_ref=signal_artifact.baseline_ref,
                tenant_id=signal_artifact.tenant_id,
                asset_id=signal_artifact.asset_id,
                cycle_id=signal_artifact.cycle_id,
                event_time=signal_artifact.event_time,
                available_time=signal_artifact.available_time,
                measurements=signal_artifact.measurements,
            )
            self.backbone_events.append(bb_event)
            self._sb_write(
                "backbone_events",
                {
                    "event_id": bb_event.event_id,
                    "prev_event_id": bb_event.prev_event_id,
                    "artifact_id": bb_event.artifact_id,
                    "baseline_ref": bb_event.baseline_ref,
                    "tenant_id": bb_event.tenant_id,
                    "asset_id": bb_event.asset_id,
                    "cycle_id": bb_event.cycle_id,
                    "event_time": bb_event.event_time.isoformat(),
                    "available_time": bb_event.available_time.isoformat(),
                    "measurements": bb_event.measurements,
                },
                upsert=True,
            )
            transition = TransitionRecordModel(
                from_cycle=prev_event.cycle_id if prev_event else None,
                to_cycle=obs.cycle_id,
                delta_vs_previous=deltas,
                slew_rate_per_sec=slews,
                artifact_id=signal_artifact.artifact_id,
                prev_record_id=prev_transition.transition_id if prev_transition else None,
                tenant_id=signal_artifact.tenant_id,
                asset_id=signal_artifact.asset_id,
            )
            self.transition_records.append(transition)
            self._sb_write(
                "transition_records",
                {
                    "transition_id": transition.transition_id,
                    "backbone_event_id": bb_event.event_id,
                    "artifact_id": transition.artifact_id,
                    "prev_record_id": transition.prev_record_id,
                    "from_cycle": transition.from_cycle,
                    "to_cycle": transition.to_cycle,
                    "delta_vs_previous": transition.delta_vs_previous,
                    "slew_rate_per_sec": transition.slew_rate_per_sec,
                },
                upsert=True,
            )
        self._persist_baseline_record(
            checked_baseline,
            target_id=f"{checked_baseline.baseline_id}-{obs.cycle_id}",
        )
        spin_res = self.run_spin(
            qg.usable_channels,
            qg.fault_channels,
            transition,
            asset_id=obs.asset_id,
            profile_id=obs.profile_id,
        )
        self._sb_write(
            "spin_results",
            {
                "spin_id": f"SPIN-{obs.asset_id}-{obs.cycle_id}-{uuid4().hex[:6]}",
                "tenant_id": obs.tenant_id,
                "asset_id": obs.asset_id,
                "cycle_id": obs.cycle_id,
                "operating_context": obs.operating_context,
                "measured_state": spin_res.measured_state,
                "state_confidence": spin_res.state_confidence,
                "independent_sources_count": spin_res.independent_sources_count,
                "evaluator_outputs": [e.model_dump(mode="json") for e in spin_res.evaluator_outputs],
            },
            upsert=True,
        )

        cleaned_obs = obs.model_copy(update={"channels": qg.usable_channels})
        all_obs = list(history_observations or []) + [cleaned_obs]
        decision = self.evaluate_and_seal(
            ActionEvaluationRequest(
                tenant_id=obs.tenant_id,
                asset_id=obs.asset_id,
                profile_id=obs.profile_id,
                proposed_action=proposed_action,
                cutoff_time=cutoff_time or obs.available_time,
                cutoff_cycle=obs.cycle_id,
                observations=all_obs,
                baseline=checked_baseline,
                state_confidence=spin_res.state_confidence,
            )
        )
        return EndToEndPipelineResponse(
            quality_gate=qg,
            cleanup_audit=cleanup,
            signal_artifact=signal_artifact,
            backbone_event=bb_event,
            transition_record=transition,
            baseline=checked_baseline,
            spin_result=spin_res,
            decision_record=decision,
        )

    def append_later_outcome(self, record_id: str, event: LaterOutcomeEvent) -> DecisionRecord8Field:
        """Appends execution/outcome as linked event without altering the sealed canonical SHA-256 digest."""
        if record_id not in self.sealed_records:
            raise KeyError(f"Record {record_id} not found")
        rec = self.sealed_records[record_id]
        self.isolated_outcomes.setdefault(record_id, []).append(event)
        rec.linked_events.append(event)
        rec.later_outcome = f"{event.event_type}: {event.detail}"
        sb = get_supabase_workspace_client()
        sb.insert_linked_event(
            event_id=event.event_id,
            record_id=record_id,
            event_type=event.event_type,
            detail=event.detail,
            recorded_by=event.recorded_by,
        )
        etype_upper = str(event.event_type or "OUTCOME_OBSERVED").strip().upper()
        if etype_upper != "EXECUTION_CONFIRMED":
            detail_lower = str(event.detail or "").lower()
            has_failure_kw = any(
                kw in detail_lower or kw in etype_upper.lower()
                for kw in ("fail", "leak", "breakdown", "seizure", "degrad", "fault")
            )
            has_negation = any(
                neg in detail_lower
                for neg in ("no conclusion", "not a failure", "healthy", "prevented", "no failure")
            )
            is_failure = ("FAILURE_CONFIRMED" in etype_upper) or (has_failure_kw and not has_negation)
            obs_ts = (
                event.recorded_at.isoformat()
                if hasattr(event.recorded_at, "isoformat")
                else str(event.recorded_at)
            )
            sb.insert_canonical_outcome(
                tenant_id=rec.tenant_id,
                asset_id=rec.asset_id,
                component_id="air_compressor",
                cycle_id=rec.cutoff_cycle,
                observation_time=obs_ts,
                ground_truth_state=etype_upper[:64],
                ground_truth_score=1.0 if is_failure else 0.0,
                is_failure=is_failure,
                source=f"LINKED_OUTCOME:{event.recorded_by}"[:64],
            )
        return rec

    def process_canonical_observation(
        self,
        canonical: Any,
        cycle_id: int,
    ) -> Optional[EndToEndPipelineResponse]:
        """
        Automatically executes Quality Gate -> Cleanup -> Backbone -> Transition -> SPIN -> Authority
        whenever EvidenceService ingests a telemetry window/cycle (zero manual trigger required).
        """
        asset_id = str((canonical.asset or {}).get("asset_id") or "APU-TRN-01")
        tenant_id = str(canonical.tenant_id or "metro_porto")
        profile_id = str(getattr(canonical, "profile_id", "metropt3_air_compressor") or "metropt3_air_compressor")
        comps = (canonical.measurements or {}).get("components") or {}

        channels: List[ChannelReading] = []
        for comp_sensors in comps.values():
            if not isinstance(comp_sensors, dict):
                continue
            for ch_name, stats in comp_sensors.items():
                if not isinstance(stats, dict):
                    continue
                is_fault = stats.get("status") == "FAULT"
                raw_val = stats.get("latest") if stats.get("latest") is not None else stats.get("median")
                channels.append(
                    ChannelReading(
                        channel=ch_name,
                        value=None if is_fault else (float(raw_val) if raw_val is not None else None),
                        unit=str(stats.get("unit") or ""),
                        provenance_group="APU_PLC_GATEWAY" if profile_id == "metropt3_air_compressor" else "PLC_GATEWAY_01",
                        is_fault=is_fault,
                        fault_code=stats.get("fault_code"),
                    )
                )
        if not channels:
            return None

        # Track genuine Stage-1 clean LOADED windows dynamically for any asset's pending/maturing baseline
        ctx_block = (canonical.measurements or {}).get("operating_context") or {}
        if ctx_block.get("is_healthy_for_maturation"):
            candidate_baselines = [
                bl for bl in self.baselines.values()
                if bl.tenant_id == tenant_id
                and bl.asset_id == asset_id
                and bl.validity_status != BaselineValidityStatus.VERIFIED
            ]
            for cand_bl in candidate_baselines:
                cand_bl.clean_active_windows += 1
                cand_bl.stable_cycles_observed = cand_bl.clean_active_windows
                updated_bl = evaluate_baseline_validity(cand_bl)
                self.baselines[cand_bl.baseline_id] = updated_bl
                self._persist_baseline_record(updated_bl)

        ev_time = canonical.timestamps.event_time or canonical.timestamps.ingestion_time
        avail_time = canonical.timestamps.available_time or canonical.timestamps.ingestion_time
        obs_input = CausalObservationInput(
            tenant_id=tenant_id,
            asset_id=asset_id,
            profile_id=profile_id,
            operating_context=getattr(canonical, "operating_context", None),
            cycle_id=cycle_id,
            documented_time=canonical.timestamps.documented_time,
            event_time=ev_time,
            ingestion_time=canonical.timestamps.ingestion_time,
            available_time=avail_time,
            channels=channels,
            is_simulated=False,
        )
        default_action = (
            ProposedActionType.CONTINUE_OPERATION
            if profile_id == "metropt3_air_compressor"
            else ProposedActionType.INSPECT_PUMP
        )
        asset_baselines = [
            bl for bl in self.baselines.values()
            if bl.tenant_id == tenant_id and bl.asset_id == asset_id
        ]
        verified_baselines = [
            bl for bl in asset_baselines
            if bl.validity_status == BaselineValidityStatus.VERIFIED
        ]
        baseline = (
            verified_baselines[-1]
            if verified_baselines
            else (asset_baselines[-1] if asset_baselines else None)
        )
        return self.execute_end_to_end(
            obs=obs_input,
            proposed_action=default_action,
            baseline=baseline,
            cutoff_time=avail_time,
        )


_shared_pipeline_service: Optional[IndustrialPipelineService] = None


def get_shared_pipeline_service() -> IndustrialPipelineService:
    global _shared_pipeline_service
    if _shared_pipeline_service is None:
        _shared_pipeline_service = IndustrialPipelineService()
    return _shared_pipeline_service

