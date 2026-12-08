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
    raw_transition_preserved: bool = True
    raw_deltas: Dict[str, float] = Field(default_factory=dict)


class BackboneEventRecord(BaseModel):
    event_id: str
    prev_event_id: Optional[str] = None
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
        self.backbone_events: List[BackboneEventRecord] = []
        self.isolated_outcomes: Dict[str, List[LaterOutcomeEvent]] = {}
        self.sealed_records: Dict[str, DecisionRecord8Field] = {}
        self._seed_action_standards_db()
        self._last_block_hash: str = self.authority_engine.genesis_hash
        self._next_block_index: int = 1
        self._seed_initial_records()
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

    def _seed_action_standards_db(self) -> None:
        from .authority_engine import FROZEN_ACTION_STANDARDS
        for act, std in FROZEN_ACTION_STANDARDS.items():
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
        """Pre-seed initial demo records so GET /records and POST /records/{id}/outcomes work immediately on startup."""
        from datetime import timedelta
        anchor = datetime(2024, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
        t_1811 = anchor + timedelta(minutes=146)
        obs_1811 = CausalObservationInput(
            tenant_id="TEN-DEMO-YARD-01",
            asset_id="EX-204",
            cycle_id=1811,
            event_time=t_1811,
            ingestion_time=t_1811 + timedelta(seconds=2),
            available_time=t_1811 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="PS1", value=145.0, unit="bar", provenance_group="PLC_GATEWAY_01"),
                ChannelReading(channel="FS1", value=17.5, unit="L/min", provenance_group="PLC_GATEWAY_01"),
                ChannelReading(channel="TS1", value=37.5, unit="degC", provenance_group="PLC_GATEWAY_01"),
            ],
        )
        for act in (ProposedActionType.INSPECT_PUMP, ProposedActionType.REPLACE_PUMP, ProposedActionType.CONTINUE_OPERATION):
            rec = self.authority_engine.evaluate(
                ActionEvaluationRequest(
                    tenant_id="TEN-DEMO-YARD-01",
                    asset_id="EX-204",
                    proposed_action=act,
                    cutoff_time=t_1811 + timedelta(seconds=10),
                    cutoff_cycle=1811,
                    observations=[obs_1811],
                ),
                previous_hash=self._last_block_hash,
                block_index=self._next_block_index,
                record_id=f"DR-LIVE-1811-{act.value[:4]}",
            )
            self._last_block_hash = rec.block_hash
            self._next_block_index += 1
            self.sealed_records[rec.record_id] = rec

    def evaluate_and_seal(self, req: ActionEvaluationRequest, record_id: Optional[str] = None) -> DecisionRecord8Field:
        """Evaluates and appends sequentially to the immutable sealed record chain (never overwrites)."""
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
                db_table="rejected_artifacts",
                reason="Conflicting payload received for already-processed cycle_id; flagged.",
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

        # 2. Transition plausibility (A04: preserve abrupt plausible drops, flag extreme implausible jumps)
        ps1_delta = transition.delta_vs_previous.get("PS1", 0.0) if transition else 0.0
        if abs(ps1_delta) > 120.0:
            trans_eval = SpinEvaluatorOutput(
                evaluator="TransitionPlausibilityEvaluator",
                status="FAIL",
                reason=f"Implausible jump PS1 delta={ps1_delta:.1f} bar.",
            )
        elif abs(ps1_delta) >= 10.0:
            trans_eval = SpinEvaluatorOutput(
                evaluator="TransitionPlausibilityEvaluator",
                status="WARN",
                reason=f"Abrupt but physically possible drop (PS1 delta={ps1_delta:.1f} bar); uncertainty preserved.",
            )
        else:
            trans_eval = SpinEvaluatorOutput(
                evaluator="TransitionPlausibilityEvaluator",
                status="PASS",
                reason="Transition within expected physical slew rate.",
            )

        # 3. Temporal consistency
        temp_eval = SpinEvaluatorOutput(
            evaluator="TemporalConsistencyEvaluator",
            status="WARN" if abs(ps1_delta) >= 5.0 else "PASS",
            reason="Trajectory shift observed." if abs(ps1_delta) >= 5.0 else "Trajectory stable.",
        )

        # 4. Cross-source consistency (A05: provenance_group aware)
        ps1_v = vals.get("PS1")
        fs1_v = vals.get("FS1")
        if ps1_v is not None and fs1_v is not None and ps1_v < 150.0 and fs1_v >= 19.0:
            cross_eval = SpinEvaluatorOutput(
                evaluator="CrossSourceConsistencyEvaluator",
                status="WARN",
                reason="PS1 dropped while FS1 remained flat; contradiction preserved.",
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
        elif ps1_v is not None and ps1_v < 150.0:
            state, conf = ("STRAIN_LIKE", 0.91 if len(groups) >= 2 else 0.72)
        else:
            state, conf = "STABLE", 0.88

        return IndustrialSpinResult(
            measured_state=state,
            state_confidence=conf,
            independent_sources_count=len(groups),
            evaluator_outputs=[integrity, trans_eval, temp_eval, cross_eval],
        )

    def execute_end_to_end(
        self,
        obs: CausalObservationInput,
        proposed_action: ProposedActionType,
        baseline: Optional[BaselineRecord] = None,
        cutoff_time: Optional[datetime] = None,
        history_observations: Optional[List[CausalObservationInput]] = None,
    ) -> EndToEndPipelineResponse:
        """Runs all 8 stages end-to-end and returns full traceable audit output."""
        prev_event = self.backbone_events[-1] if self.backbone_events else None
        qg = self.run_quality_gate(
            tenant_id=obs.tenant_id,
            asset_id=obs.asset_id,
            cycle_id=obs.cycle_id,
            event_time=obs.event_time,
            channels=obs.channels,
            last_event_time=prev_event.event_time if prev_event else None,
        )

        # Compute deltas against previous BackboneEvent (guard division by zero)
        curr_vals = {c.channel: c.value for c in qg.usable_channels if not c.is_fault and c.value is not None}
        deltas: Dict[str, float] = {}
        slews: Dict[str, float] = {}
        if prev_event:
            dt_sec = max((obs.event_time - prev_event.event_time).total_seconds(), 1.0)
            for k, v in curr_vals.items():
                if k in prev_event.measurements:
                    d = round(v - prev_event.measurements[k], 4)
                    deltas[k] = d
                    slews[k] = round(d / dt_sec, 6)

        cleanup = CleanupAuditRecord(
            cycle_id=obs.cycle_id,
            clamped_channels=[],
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

        bb_event = None
        transition = None
        if qg.http_status in (200,) and curr_vals:
            bb_event = BackboneEventRecord(
                event_id=f"BB-{obs.asset_id}-{obs.cycle_id}-{uuid4().hex[:6]}",
                prev_event_id=prev_event.event_id if prev_event else None,
                tenant_id=obs.tenant_id,
                asset_id=obs.asset_id,
                cycle_id=obs.cycle_id,
                event_time=obs.event_time,
                available_time=obs.available_time,
                measurements=curr_vals,
            )
            self.backbone_events.append(bb_event)
            self._sb_write(
                "backbone_events",
                {
                    "event_id": bb_event.event_id,
                    "prev_event_id": bb_event.prev_event_id,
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
            )
            self._sb_write(
                "transition_records",
                {
                    "transition_id": transition.transition_id,
                    "backbone_event_id": bb_event.event_id,
                    "from_cycle": transition.from_cycle,
                    "to_cycle": transition.to_cycle,
                    "delta_vs_previous": transition.delta_vs_previous,
                    "slew_rate_per_sec": transition.slew_rate_per_sec,
                },
                upsert=True,
            )

        checked_baseline = evaluate_baseline_validity(baseline)
        self._sb_write(
            "baseline_versions",
            {
                "baseline_id": f"{checked_baseline.baseline_id}-{obs.cycle_id}",
                "tenant_id": obs.tenant_id,
                "asset_id": obs.asset_id,
                "baseline_origin": checked_baseline.baseline_origin,
                "operating_regime": checked_baseline.operating_regime,
                "baseline_version": checked_baseline.baseline_version,
                "maturity_status": "MATURE" if checked_baseline.stable_cycles_observed >= 10 else "MATURING",
                "validity_status": checked_baseline.validity_status.value,
                "drift_status": checked_baseline.drift_status,
                "stable_cycles_observed": checked_baseline.stable_cycles_observed,
                "independently_verified": checked_baseline.independently_verified,
            },
            upsert=True,
        )
        spin_res = self.run_spin(qg.usable_channels, qg.fault_channels, transition)
        self._sb_write(
            "spin_results",
            {
                "spin_id": f"SPIN-{obs.asset_id}-{obs.cycle_id}-{uuid4().hex[:6]}",
                "tenant_id": obs.tenant_id,
                "asset_id": obs.asset_id,
                "cycle_id": obs.cycle_id,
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
        get_supabase_workspace_client().insert_linked_event(
            event_id=event.event_id,
            record_id=record_id,
            event_type=event.event_type,
            detail=event.detail,
            recorded_by=event.recorded_by,
        )
        return rec

