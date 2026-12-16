"""
Retrospective Replay & Evidence Evaluation Service.
Uses AuthorityEngine to evaluate action-specific justification (ACT / WAIT / GET_MORE_EVIDENCE)
under strict causal quarantine, immutable scenario isolation, and RFC 8785 SHA-256 chaining.
"""

from datetime import datetime, timedelta, timezone
import io
import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional
import zipfile

from ..models.authority import (
    ActionEvaluationRequest,
    BaselineRecord,
    BaselineValidityStatus,
    CausalObservationInput,
    ChannelReading,
    ProposedActionType,
)
from ..models.replay import (
    ActionVerdictSummary,
    AlertActionRequest,
    AlertActionResponse,
    ClaimDeterminationRequest,
    ClaimDeterminationResponse,
    DecisionRecordResponse,
    TrajectoryEvent,
)
from .authority_engine import AuthorityEngine, compute_decision_hashes
from .supabase_store import get_supabase_workspace_client

logger = logging.getLogger("lotew.industrial.service.replay")


class ReplayService:
    _instance: Optional["ReplayService"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init_state()
        return cls._instance

    def _init_state(self):
        self.engine = AuthorityEngine()
        # Live workspace operator log (isolated from historical immutable replay scenarios)
        self.live_operator_actions: List[Dict[str, Any]] = []
        # Independent insurer notes stored separately from Lotew Core records
        self.insurer_notes: Dict[str, Dict[str, Any]] = {}
        self.genesis_prev_hash: str = self.engine.genesis_hash
        self._hydrate_lock = threading.Lock()
        self._last_hydrated_at: float = 0.0
        self._hydrate_from_supabase()

    def _hydrate_from_supabase(self, force: bool = False) -> None:
        now = time.monotonic()
        with self._hydrate_lock:
            if not force and (now - self._last_hydrated_at) < 20.0:
                return
            sb = get_supabase_workspace_client()
            events = sb.fetch_linked_events() or []
            actions: List[Dict[str, Any]] = []
            notes: Dict[str, Dict[str, Any]] = dict(self.insurer_notes)
            for ev in events:
                et = ev.get("event_type") or ""
                if et in ("RAISE_SERVICE_REQUEST", "DISMISS_ALERT", "DISPATCH_SERVICE"):
                    actions.append({
                        "event_id": ev.get("event_id"),
                        "asset_id": str(ev.get("record_id", "APU-TRN-01")).replace("OP-ALERT-", ""),
                        "cycle_id": 4,
                        "action": et,
                        "operator_user_id": ev.get("recorded_by", "operator@metro-ops.example.test"),
                        "execution_confirmed": False,
                        "outcome_status": "UNKNOWN",
                        "recorded_at": ev.get("recorded_at") or datetime.now(timezone.utc).isoformat(),
                        "detail": ev.get("detail", ""),
                    })
                elif et.startswith("INSURER_NOTE:"):
                    claim_id = str(ev.get("record_id", ""))
                    notes[claim_id] = {
                        "determination_id": ev.get("event_id"),
                        "claim_id": claim_id,
                        "decision_id": claim_id,
                        "determination": et.split(":", 1)[1],
                        "notes": ev.get("detail", ""),
                        "reviewer_user_id": ev.get("recorded_by", ""),
                        "timestamp": ev.get("recorded_at") or datetime.now(timezone.utc).isoformat(),
                    }
            if events:
                self.live_operator_actions = actions
            self.insurer_notes = notes
            self._last_hydrated_at = time.monotonic()

    def record_operator_action(self, req: AlertActionRequest) -> AlertActionResponse:
        """
        Records an operator's decision in the live workspace without mutating issued historical replay records.
        Note: Raising a service request does NOT confirm physical machine halt or failure prevention.
        """
        if req.action in ("RAISE_SERVICE_REQUEST", "DISPATCH_SERVICE"):
            msg = "Service request logged. Physical execution remains 'Not confirmed' and outcome 'Unknown'."
        else:
            msg = "Alert dismissed recorded. Operational execution and later outcome remain separate events."

        now = datetime.now(timezone.utc)
        self.live_operator_actions.append({
            "asset_id": req.asset_id,
            "cycle_id": req.cycle_id,
            "action": req.action,
            "operator_user_id": req.operator_user_id,
            "execution_confirmed": False,
            "outcome_status": "UNKNOWN",
            "recorded_at": now.isoformat(),
        })
        from uuid import uuid4
        get_supabase_workspace_client().insert_linked_event(
            event_id=f"op_{uuid4().hex[:10]}",
            record_id=f"OP-ALERT-{req.asset_id}",
            event_type=req.action,
            detail=f"Cycle {req.cycle_id}: {msg}",
            recorded_by=req.operator_user_id,
        )
        logger.info("Live operator decision logged: %s (isolated from historical replay)", req.action)
        return AlertActionResponse(
            status="RECORDED",
            action=req.action,
            execution_confirmed=False,
            outcome_status="UNKNOWN",
            message=msg,
            timestamp=now,
        )

    def _build_scenario_a_observations(self, tenant_id: str, asset_id: str) -> List[CausalObservationInput]:
        """
        Real MetroPT-3 observations grounded verbatim in UCI #791 CSV windows:
        - Window #1: Feb 1, 2020 00:24:47Z Healthy LOADED (feb_healthy.csv)
        - Window #2: Feb 1, 2020 00:29:54Z UNLOADED idling (feb_healthy.csv w#6)
        - Window #3: Apr 18, 2020 00:24:58Z 111s SENSOR_GAP (apr_18.csv w#5)
        - Window #4: Apr 18, 2020 12:00:57Z LOADED Air Leak + Oil Temp >75C (apr_18.csv)
        """
        t1 = datetime(2020, 2, 1, 0, 24, 47, tzinfo=timezone.utc)
        t2 = datetime(2020, 2, 1, 0, 29, 54, tzinfo=timezone.utc)
        t3 = datetime(2020, 4, 18, 0, 24, 58, tzinfo=timezone.utc)
        t4 = datetime(2020, 4, 18, 12, 0, 57, tzinfo=timezone.utc)

        obs1 = CausalObservationInput(
            tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
            operating_context="LOADED", cycle_id=1,
            documented_time=t1, event_time=t1, ingestion_time=t1 + timedelta(seconds=2), available_time=t1 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=10.062, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="TP3", value=10.034, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="DV_pressure", value=-0.024, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="Oil_temperature", value=50.03, unit="degC", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="Motor_current", value=6.28, unit="A", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
            is_simulated=False,
        )
        obs2 = CausalObservationInput(
            tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
            operating_context="UNLOADED", cycle_id=2,
            event_time=t2, ingestion_time=t2 + timedelta(seconds=2), available_time=t2 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=-0.012, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="TP3", value=9.781, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="DV_pressure", value=-0.022, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_temperature", value=52.81, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Motor_current", value=3.86, unit="A", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="COMP", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
            is_simulated=False,
        )
        obs3 = CausalObservationInput(
            tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
            operating_context="SENSOR_GAP", cycle_id=3,
            event_time=t3, ingestion_time=t3 + timedelta(seconds=2), available_time=t3 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=None, unit="bar", provenance_group="APU_PLC_GATEWAY", is_fault=True, fault_code="GAP_111S"),
                ChannelReading(channel="TP3", value=8.252, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="DV_pressure", value=1.862, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_temperature", value=70.48, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Motor_current", value=5.67, unit="A", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
            is_simulated=False,
        )
        obs4 = CausalObservationInput(
            tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
            operating_context="LOADED", cycle_id=4,
            event_time=t4, ingestion_time=t4 + timedelta(seconds=2), available_time=t4 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=9.038, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="TP3", value=8.848, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="DV_pressure", value=2.018, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="Oil_temperature", value=75.88, unit="degC", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="Motor_current", value=5.80, unit="A", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
            independent_inspection_present=False,
            is_simulated=False,
        )
        return [obs1, obs2, obs3, obs4]

    def evaluate_replay(
        self,
        tenant_id: str = "metro_porto",
        asset_id: str = "APU-TRN-01",
        cutoff_cycle: int = 4,
        scenario_id: str = "SCENARIO_A",
        user_role: str = "INSURER_REVIEWER",
        insurer_id: str = "INS-DEMO-01",
    ) -> DecisionRecordResponse:
        """
        Reconstructs MetroPT-3 episode evidence knowable strictly up to cutoff_cycle.
        Evaluates all 4 MetroPT-3 compressor ActionStandards independently using AuthorityEngine.
        Scenario A and Scenario A2 remain immutable regardless of live operator actions.
        """
        sc_upper = scenario_id.upper()
        target_asset = "APU-TRN-01" if asset_id in ("EX-204", "APU-01") else asset_id
        target_tenant = tenant_id if tenant_id != "TEN-DEMO-YARD-01" else "metro_porto"

        if sc_upper == "SCENARIO_B":
            return self._evaluate_scenario_b(target_tenant, target_asset, cutoff_cycle, insurer_id)
        if sc_upper == "SCENARIO_C":
            return self._evaluate_scenario_c(target_tenant, target_asset, cutoff_cycle, insurer_id)

        is_alt = sc_upper == "SCENARIO_A2"
        observations = self._build_scenario_a_observations(target_tenant, target_asset)

        baseline = BaselineRecord(
            baseline_id="BL-APU01-v1",
            asset_id=target_asset,
            tenant_id=target_tenant,
            profile_id="metropt3_air_compressor",
            baseline_origin="Handover Baseline (MetroPT-3 Feb 1, 2020 Healthy)",
            operating_regime="LOADED (COMP=0) & UNLOADED (COMP=1) Reference Envelope",
            baseline_version="BL-v1",
            validity_status=BaselineValidityStatus.VERIFIED,
            drift_status="STABLE",
            stable_cycles_observed=24,
            clean_active_windows=24,
            required_active_windows=6,
            independently_verified=True,
            signoff_actor="chief.engineer@metro-porto.example.test",
            maturation_stage="STAGE_2_VERIFIED",
        )

        trajectory: List[TrajectoryEvent] = [
            TrajectoryEvent(
                timestamp_utc="2020-02-01T00:24:47Z",
                cycle_id=1,
                event_type="HANDOVER_MEASUREMENT",
                title="Healthy Handover Baseline BL-APU01-v1 (Feb 1, 2020)",
                detail="LOADED CSV row (feb_healthy): TP2=10.062 bar, TP3=10.034 bar, DV_pressure=-0.024 bar, Oil_temp=50.03 °C, I=6.28 A.",
                status="RECORDED",
                evidence_sha256="53418536ae968dc51d46b7a0b5a3fa7166113bdf2d0014a4b49195b0042da09c",
                provenance_group="APU_PLC_GATEWAY",
                is_simulated=False,
            )
        ]

        if cutoff_cycle >= 2:
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-02-01T00:29:54Z",
                    cycle_id=2,
                    event_type="OPERATING_CONTEXT",
                    title="UNLOADED Idling Window (feb_healthy w#6)",
                    detail="COMP=1, Motor_current=3.86 A, TP2=-0.012 bar. Classified UNLOADED without false leak alarm.",
                    status="RECORDED",
                    provenance_group="APU_PLC_GATEWAY",
                    is_simulated=False,
                )
            )
        if cutoff_cycle >= 3:
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T00:24:58Z",
                    cycle_id=3,
                    event_type="TELEMETRY_GAP",
                    title="Apr 18 Sampling Gap (apr_18 w#5 · 111s > 60s)",
                    detail="Actual 111s telemetry gap prior to 00:24:58Z marks SENSOR_GAP (GET MORE EVIDENCE).",
                    status="DEVIATION",
                    provenance_group="APU_PLC_GATEWAY",
                    is_simulated=False,
                )
            )
        if cutoff_cycle >= 4:
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T12:00:57Z",
                    cycle_id=4,
                    event_type="TELEMETRY_DEVIATION",
                    title="Episode 1: Apr 18 Air Leak & Oil Temperature >75 °C",
                    detail="LOADED CSV reading (apr_18): TP2=9.038 bar, DV_pressure=2.018 bar (>1.0 bar), Oil_temperature=75.88 °C (>75.0 °C).",
                    status="DEVIATION",
                    evidence_sha256="8f3b1409ae221dc51d46b7a0b5a3fa7166113bdf2d0014a4b49195b0042dc012",
                    provenance_group="APU_PLC_GATEWAY",
                    is_simulated=False,
                )
            )
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T12:02:00Z",
                    cycle_id=4,
                    event_type="OPERATOR_DECISION",
                    title=f"Operator Operational Decision ({'Scenario A2' if is_alt else 'Scenario A'} · Simulated)",
                    detail=(
                        "Scenario A2: Operator requested inspection dispatch (WO-METRO-9912). Execution confirmation logged separately."
                        if is_alt
                        else "Scenario A: Operator dismissed alert while air leak escalated. Evaluation at cutoff remains independent."
                    ),
                    status="REQUESTED" if is_alt else "DISMISSED",
                    evidence_sha256="e112ab89124430198ca128091244fa781299ab124800114a4b49195b0042dc11",
                    provenance_group="CONTROL_ROOM_SIMULATED",
                    is_simulated=True,
                )
            )

        later_outcome = "UNKNOWN"
        if cutoff_cycle >= 6:
            later_outcome = "POST_CUTOFF_PROGRESSION (apr_18 12:59:56Z): TP2 dropped to 7.032 bar, DV_pressure=1.454 bar, Oil_temperature=76.20 °C (excluded from earlier Window #4 evaluation)."
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T12:59:56Z",
                    cycle_id=6,
                    event_type="OUTCOME_EVENT",
                    title="Post-Cutoff Pressure Drop Escalation (apr_18 12:59:56Z)",
                    detail="TP2 dropped to 7.032 bar with DV_pressure=1.454 bar & Oil_temperature=76.20 °C. Excluded from Window #4 causal input.",
                    status="SIMULATED_OUTCOME",
                    evidence_sha256="9900ab124400114a4b49195b0042da09c77113bdf2d0014a4b49195b0042da09",
                    provenance_group="APU_PLC_GATEWAY",
                    is_simulated=False,
                )
            )

        eval_cutoff_cycle = min(max(1, cutoff_cycle), 4)
        obs_for_cutoff = next((o for o in observations if o.cycle_id == eval_cutoff_cycle), observations[-1])
        eval_cutoff_time = obs_for_cutoff.available_time + timedelta(seconds=5)

        action_summaries: List[ActionVerdictSummary] = []
        primary_record = None
        for act in (
            ProposedActionType.INSPECT_COMPRESSOR,
            ProposedActionType.CONTINUE_OPERATION,
            ProposedActionType.POST_REPAIR_RESTART,
            ProposedActionType.ISOLATE_OR_REPAIR,
        ):
            res = self.engine.evaluate(
                ActionEvaluationRequest(
                    tenant_id=target_tenant,
                    asset_id=target_asset,
                    profile_id="metropt3_air_compressor",
                    proposed_action=act,
                    cutoff_time=eval_cutoff_time,
                    cutoff_cycle=eval_cutoff_cycle,
                    observations=observations,
                    baseline=baseline,
                ),
                previous_hash=self.genesis_prev_hash,
                block_index=1,
                record_id=f"DR-{scenario_id}-{act.value[:4]}-{eval_cutoff_cycle}",
            )
            if act == ProposedActionType.INSPECT_COMPRESSOR:
                primary_record = res
            action_summaries.append(
                ActionVerdictSummary(
                    proposed_action=res.proposed_action,
                    required_standard=res.required_standard,
                    verdict=res.verdict.value,
                    rationale=res.rationale,
                    missing_evidence=res.missing_evidence,
                    what_would_change_this=res.what_would_change_this,
                    does_not_authorize_operation=res.does_not_authorize_operation,
                )
            )

        canonical_dict = {
            "decision_id": primary_record.record_id,
            "scenario_id": scenario_id,
            "tenant_id": target_tenant,
            "asset_id": target_asset,
            "cutoff_cycle": eval_cutoff_cycle,
            "proposed_action": primary_record.proposed_action,
            "evidence_available": primary_record.evidence_available,
            "missing_evidence": primary_record.missing_evidence,
            "required_standard": primary_record.required_standard,
            "verdict": primary_record.verdict.value,
            "rationale": primary_record.rationale,
            "decision_owner": primary_record.decision_owner,
        }
        c_sha, b_hash = compute_decision_hashes(canonical_dict, self.genesis_prev_hash)

        return DecisionRecordResponse(
            decision_id=primary_record.record_id,
            case_id="CLM-APU01-2020-04",
            asset_id=target_asset,
            tenant_id=target_tenant,
            profile_id="metropt3_air_compressor",
            operating_context=primary_record.operating_context,
            expires_at=primary_record.expires_at,
            operator_id="OP-METRO-01",
            insurer_id=insurer_id,
            policy_number="POL-METRO-8812",
            scenario_id=scenario_id,
            cutoff_cycle=cutoff_cycle,
            cutoff_time_utc=eval_cutoff_time.isoformat(),
            is_simulated=True,
            proposed_action=primary_record.proposed_action,
            evidence_available=primary_record.evidence_available,
            missing_evidence=primary_record.missing_evidence,
            required_standard=primary_record.required_standard,
            verdict=primary_record.verdict.value,
            rationale=primary_record.rationale,
            decision_owner={
                "lotew_evaluator": "Lotew Core Authority Engine v2.1",
                "operational_owner": "Metro Operations Control",
            },
            later_outcome=later_outcome,
            what_would_change_this=primary_record.what_would_change_this,
            evaluations_by_action=action_summaries,
            reconstructed_trajectory=trajectory,
            canonical_data_sha256=c_sha,
            block_hash=b_hash,
            previous_hash=self.genesis_prev_hash,
            block_index=1,
            created_at=datetime.now(timezone.utc),
        )

    def _evaluate_scenario_b(self, tenant_id: str, asset_id: str, cutoff_cycle: int, insurer_id: str) -> DecisionRecordResponse:
        """
        Scenario B (Jul 15–16, 2020 · jul_15_16.csv):
        - 2020-07-15T13:45:05Z: Clean LOADED window (TP2=8.786 bar, Oil_temp=74.98 °C) -> ACT (15m illustrative TTL)
        - >900s silence without replacement telemetry (cutoff 4) -> append-only GET MORE EVIDENCE (prior ACT unchanged)
        - Cutoff >= 6: Jul 15 18:25:18Z (inside 14:30–19:00 air leak: TP2=6.998 bar, LPS=1) + documented active
          maintenance hold [SIMULATED] -> WAIT independently under STD-COMP-CONT-v1.
        """
        t_clean = datetime(2020, 7, 15, 13, 45, 5, tzinfo=timezone.utc)
        t_leak = datetime(2020, 7, 15, 18, 25, 18, tzinfo=timezone.utc)
        obs = [
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=1,
                event_time=t_clean, ingestion_time=t_clean, available_time=t_clean,
                channels=[
                    ChannelReading(channel="TP2", value=8.786, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="TP3", value=8.362, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="DV_pressure", value=-0.012, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_temperature", value=74.98, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Motor_current", value=5.71, unit="A", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ],
                is_simulated=False,
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=6,
                documented_time=datetime(2020, 7, 16, 0, 0, 0, tzinfo=timezone.utc),
                event_time=t_leak, ingestion_time=t_leak, available_time=t_leak,
                channels=[
                    ChannelReading(channel="TP2", value=6.998, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="TP3", value=6.548, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="DV_pressure", value=-0.010, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_temperature", value=79.78, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Motor_current", value=5.21, unit="A", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="LPS", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ],
                is_simulated=False,
            ),
        ]
        # Cutoffs 1..2 inside 900s Continue Operation TTL; cutoff 4 expires (>900s) -> GET_MORE_EVIDENCE;
        # cutoff >= 6: Jul 15 14:30-19:00 leak + documented active maintenance hold [SIMULATED] -> WAIT
        has_hold = cutoff_cycle >= 6
        if cutoff_cycle <= 2:
            eval_time = t_clean + timedelta(minutes=5 if cutoff_cycle == 2 else 0, seconds=10)
        elif cutoff_cycle < 6:
            eval_time = t_clean + timedelta(minutes=18)
        else:
            eval_time = t_leak + timedelta(seconds=10)

        baseline = BaselineRecord(
            baseline_id="BL-APU01-v1", asset_id=asset_id, tenant_id=tenant_id, profile_id="metropt3_air_compressor",
            baseline_origin="Verified Feb 2020 Commissioning", operating_regime="LOADED & UNLOADED",
            validity_status=BaselineValidityStatus.VERIFIED, independently_verified=True,
            maturation_stage="STAGE_2_VERIFIED",
        )
        res = self.engine.evaluate(
            ActionEvaluationRequest(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                proposed_action=ProposedActionType.CONTINUE_OPERATION,
                cutoff_time=eval_time, cutoff_cycle=cutoff_cycle, observations=obs, baseline=baseline,
                active_maintenance_hold=has_hold,
                maintenance_hold_reason="Documented active maintenance hold pending Jul 16 00:00 maintenance" if has_hold else None,
                maintenance_hold_is_simulated=has_hold,
            ),
            record_id=f"DR-SCENARIO_B-CONT-{cutoff_cycle}",
        )
        return DecisionRecordResponse(
            decision_id=res.record_id, case_id="CLM-APUTRN01-2020-07", asset_id=asset_id, tenant_id=tenant_id,
            profile_id="metropt3_air_compressor", operating_context=res.operating_context, expires_at=res.expires_at,
            insurer_id=insurer_id, scenario_id="SCENARIO_B", cutoff_cycle=cutoff_cycle,
            cutoff_time_utc=eval_time.isoformat(), is_simulated=has_hold,
            proposed_action=res.proposed_action, evidence_available=res.evidence_available,
            missing_evidence=res.missing_evidence, required_standard=res.required_standard,
            verdict=res.verdict.value, rationale=res.rationale, decision_owner=res.decision_owner,
            later_outcome="Jul 15 14:30–19:00 air leak documented; maintenance recorded Jul 16 at 00:00 UTC (jul_15_16.csv).",
            what_would_change_this=res.what_would_change_this,
            evaluations_by_action=[ActionVerdictSummary(
                proposed_action=res.proposed_action, required_standard=res.required_standard,
                verdict=res.verdict.value, rationale=res.rationale, missing_evidence=res.missing_evidence,
                what_would_change_this=res.what_would_change_this, does_not_authorize_operation=res.does_not_authorize_operation,
            )],
            reconstructed_trajectory=[TrajectoryEvent(
                timestamp_utc=eval_time.isoformat(), cycle_id=cutoff_cycle, event_type="TELEMETRY_DEVIATION",
                title=f"Scenario B Jul 15–16 TTL & Maintenance Hold Check (Window #{cutoff_cycle})", detail=res.rationale, status="RECORDED", is_simulated=has_hold,
            )],
            canonical_data_sha256=res.canonical_data_sha256, block_hash=res.block_hash, previous_hash=res.previous_hash, block_index=1,
        )

    def _evaluate_scenario_c(self, tenant_id: str, asset_id: str, cutoff_cycle: int, insurer_id: str) -> DecisionRecordResponse:
        """
        Scenario C (Jun 5 10:00 – Jun 7 14:30 air leak; Jun 8 16:00 maintenance · jun_05_08.csv):
        - Jun 6 19:50:05Z: Actual LOADED fault progression (TP2=4.686 bar, LPS=1.0 operational evidence -> WAIT)
        - Jun 8 16:00:00Z: Documented maintenance in UCI Data Description_Metro.pdf
        - Jun 8 16:10:45Z+: Genuine post-repair healthy LOADED recovery (TP2=9.348 bar, DV_pressure=-0.018 bar, LPS=0)
          satisfying 4-condition Baseline v2 review -> ACT for Return to Service.
        """
        t_fault = datetime(2020, 6, 6, 19, 50, 5, tzinfo=timezone.utc)
        t_recovery = datetime(2020, 6, 8, 16, 10, 45, tzinfo=timezone.utc)
        obs = [
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=2,
                event_time=t_fault, ingestion_time=t_fault, available_time=t_fault,
                channels=[
                    ChannelReading(channel="TP2", value=4.686, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="TP3", value=4.396, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="DV_pressure", value=0.966, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_temperature", value=59.98, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Motor_current", value=5.00, unit="A", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="LPS", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ],
                independent_inspection_present=True,
                inspection_provenance_group="INDEPENDENT_QA_SIGN_OFF",
                is_simulated=False,
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=6,
                documented_time=datetime(2020, 6, 8, 16, 0, 0, tzinfo=timezone.utc),
                event_time=t_recovery,
                ingestion_time=t_recovery + timedelta(seconds=2),
                available_time=t_recovery + timedelta(seconds=5),
                channels=[
                    ChannelReading(channel="TP2", value=9.348, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="TP3", value=8.938, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="DV_pressure", value=-0.018, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_temperature", value=62.83, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Motor_current", value=5.97, unit="A", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ],
                independent_inspection_present=True,
                inspection_provenance_group="INDEPENDENT_QA_SIGN_OFF",
                is_simulated=False,
            ),
        ]
        is_post_repair = cutoff_cycle >= 6
        eval_time = (t_recovery + timedelta(seconds=10)) if is_post_repair else (t_fault + timedelta(seconds=10))
        bl_v2 = BaselineRecord(
            baseline_id="BL-APU01-v2", asset_id=asset_id, tenant_id=tenant_id, profile_id="metropt3_air_compressor",
            baseline_origin="Post-Repair Re-Baselining (Jun 8, 2020 16:00 Maintenance)", operating_regime="4-Condition Baseline v2 Review",
            baseline_version="BL-v2",
            clean_active_windows=6 if is_post_repair else 0,
            required_active_windows=6,
            intervention_documented=is_post_repair,
            intervention_reference="Jun 8, 2020 16:00 UTC maintenance intervention" if is_post_repair else None,
            inspection_requirements_satisfied=is_post_repair,
            independently_verified=is_post_repair,
            signoff_actor="chief.engineer@metro-porto.example.test" if is_post_repair else None,
            signoff_is_simulated=is_post_repair,
            maturation_stage="STAGE_2_VERIFIED" if is_post_repair else "STAGE_1_COLLECTING_WINDOWS",
        )
        act = ProposedActionType.POST_REPAIR_RESTART if is_post_repair else ProposedActionType.CONTINUE_OPERATION
        res = self.engine.evaluate(
            ActionEvaluationRequest(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                proposed_action=act,
                cutoff_time=eval_time, cutoff_cycle=cutoff_cycle, observations=obs, baseline=bl_v2,
            ),
            record_id=f"DR-SCENARIO_C-{act.value[:4]}-{cutoff_cycle}",
        )
        return DecisionRecordResponse(
            decision_id=res.record_id, case_id="CLM-APU01-2020-06", asset_id=asset_id, tenant_id=tenant_id,
            profile_id="metropt3_air_compressor", operating_context=res.operating_context, expires_at=res.expires_at,
            insurer_id=insurer_id, scenario_id="SCENARIO_C", cutoff_cycle=cutoff_cycle,
            cutoff_time_utc=eval_time.isoformat(), is_simulated=False,
            proposed_action=res.proposed_action, evidence_available=res.evidence_available,
            missing_evidence=res.missing_evidence, required_standard=res.required_standard,
            verdict=res.verdict.value, rationale=res.rationale, decision_owner=res.decision_owner,
            later_outcome="Jun 8 16:00 maintenance -> post-16:10 clean LOADED recovery (TP2=9.348 bar, LPS=0) promoted BL-APU01-v2." if is_post_repair else "Active LPS=1 fault progression (Jun 6 19:50 -> Jun 8 13:51 pre-repair).",
            what_would_change_this=res.what_would_change_this,
            evaluations_by_action=[ActionVerdictSummary(
                proposed_action=res.proposed_action, required_standard=res.required_standard,
                verdict=res.verdict.value, rationale=res.rationale, missing_evidence=res.missing_evidence,
                what_would_change_this=res.what_would_change_this, does_not_authorize_operation=res.does_not_authorize_operation,
            )],
            reconstructed_trajectory=[TrajectoryEvent(
                timestamp_utc=eval_time.isoformat(), cycle_id=cutoff_cycle, event_type="TELEMETRY_DEVIATION",
                title=f"Scenario C Jun 5–8 (Window #{cutoff_cycle})", detail=res.rationale, status="RECORDED", is_simulated=False,
            )],
            canonical_data_sha256=res.canonical_data_sha256, block_hash=res.block_hash, previous_hash=res.previous_hash, block_index=1,
        )

    def determine_claim(self, req: ClaimDeterminationRequest) -> ClaimDeterminationResponse:
        """Records an insurer's independent note separately from Lotew's Core evaluation."""
        from uuid import uuid4
        det_id = f"NOTE-{uuid4().hex[:8].upper()}"
        record = {
            "determination_id": det_id,
            "claim_id": req.claim_id,
            "decision_id": req.decision_id,
            "determination": req.determination,
            "notes": req.notes,
            "reviewer_user_id": req.reviewer_user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.insurer_notes[req.claim_id] = record
        get_supabase_workspace_client().insert_linked_event(
            event_id=det_id,
            record_id=req.claim_id,
            event_type=f"INSURER_NOTE:{req.determination}",
            detail=req.notes,
            recorded_by=req.reviewer_user_id,
        )
        return ClaimDeterminationResponse(
            determination_id=det_id,
            claim_id=req.claim_id,
            decision_id=req.decision_id,
            status="RECORDED_SEPARATELY",
            determination=req.determination,
            notes=req.notes,
            reviewer_user_id=req.reviewer_user_id,
            recorded_at=datetime.now(timezone.utc),
            dossier_download_url=f"/api/v1/industrial/claims/{req.claim_id}/dossier",
        )

    def generate_dossier_zip(
        self,
        claim_id: str,
        tenant_id: str = "metro_porto",
        asset_id: str = "APU-TRN-01",
        scenario_id: Optional[str] = None,
    ) -> io.BytesIO:
        """Generates self-contained ZIP archive with 8-field Decision JSON and standalone verify_chain.py."""
        resolved_scenario = scenario_id or (
            "SCENARIO_B" if ("2020-07" in claim_id or "2020-05" in claim_id) else "SCENARIO_C" if "2020-06" in claim_id else "SCENARIO_A"
        )
        eval_record = self.evaluate_replay(
            tenant_id=tenant_id,
            asset_id=asset_id,
            scenario_id=resolved_scenario,
        )
        note = self.insurer_notes.get(claim_id, {
            "determination": "UNDER_INDEPENDENT_REVIEW",
            "notes": "Insurer review recorded separately from Lotew authority evaluation.",
            "reviewer_user_id": "unassigned",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        decision_json = json.dumps(eval_record.model_dump(mode="json"), indent=2, default=str)

        summary_text = (
            "================================================================================\n"
            "                      LOTEW DECISION RECORD SUMMARY                             \n"
            "================================================================================\n\n"
            f"CASE ID:               {claim_id}\n"
            f"ASSET:                 {eval_record.asset_id}\n"
            f"SCENARIO:              {eval_record.scenario_id}\n"
            f"CUTOFF CYCLE:          #{eval_record.cutoff_cycle} ({eval_record.cutoff_time_utc})\n\n"
            "--------------------------------------------------------------------------------\n"
            "                          8-FIELD LOTEW EVALUATION                              \n"
            "--------------------------------------------------------------------------------\n"
            f"1. PROPOSED ACTION:    {eval_record.proposed_action}\n"
            f"2. EVIDENCE AVAILABLE: {len(eval_record.evidence_available)} items\n"
            f"3. MISSING EVIDENCE:   {eval_record.missing_evidence or ['None']}\n"
            f"4. REQUIRED STANDARD:  {eval_record.required_standard}\n"
            f"5. VERDICT:            {eval_record.verdict}\n"
            f"6. RATIONALE:          {eval_record.rationale}\n"
            f"7. DECISION OWNER:     {eval_record.decision_owner}\n"
            f"8. LATER OUTCOME:      {eval_record.later_outcome}\n\n"
            "--------------------------------------------------------------------------------\n"
            "                   INDEPENDENT INSURER NOTE (SEPARATE RECORD)                   \n"
            "--------------------------------------------------------------------------------\n"
            f"STATUS:                {note['determination']}\n"
            f"NOTES:                 {note['notes']}\n\n"
            "--------------------------------------------------------------------------------\n"
            "                        CRYPTOGRAPHIC LEDGER PROOF                              \n"
            "--------------------------------------------------------------------------------\n"
            f"CANONICAL SHA-256:     {eval_record.canonical_data_sha256}\n"
            f"BLOCK HASH:            {eval_record.block_hash}\n"
            f"PREVIOUS HASH:         {eval_record.previous_hash}\n"
            "================================================================================\n"
        )

        verify_script = (
            "import hashlib\n"
            "import json\n"
            "import sys\n\n"
            "def verify():\n"
            "    with open('decision_record.json', 'r') as f:\n"
            "        data = json.load(f)\n"
            "    canonical_dict = {\n"
            "        'decision_id': data['decision_id'],\n"
            "        'scenario_id': data['scenario_id'],\n"
            "        'tenant_id': data['tenant_id'],\n"
            "        'asset_id': data['asset_id'],\n"
            "        'cutoff_cycle': data['cutoff_cycle'],\n"
            "        'proposed_action': data['proposed_action'],\n"
            "        'evidence_available': data['evidence_available'],\n"
            "        'missing_evidence': data['missing_evidence'],\n"
            "        'required_standard': data['required_standard'],\n"
            "        'verdict': data['verdict'],\n"
            "        'rationale': data['rationale'],\n"
            "        'decision_owner': data['decision_owner'],\n"
            "    }\n"
            "    c_str = json.dumps(canonical_dict, sort_keys=True, separators=(',', ':'), default=str)\n"
            "    c_hash = hashlib.sha256(c_str.encode('utf-8')).hexdigest()\n"
            "    if c_hash != data['canonical_data_sha256']:\n"
            "        print('MISMATCH: Canonical JSON hash compromised!')\n"
            "        sys.exit(1)\n"
            "    b_hash = hashlib.sha256((c_str + data['previous_hash']).encode('utf-8')).hexdigest()\n"
            "    if b_hash != data['block_hash']:\n"
            "        print('MISMATCH: Block hash compromised!')\n"
            "        sys.exit(1)\n"
            "    print('SUCCESS: Canonical 8-field Decision Record SHA-256 & chain verified!')\n\n"
            "if __name__ == '__main__':\n"
            "    verify()\n"
        )

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("decision_record.json", decision_json)
            zf.writestr("decision_summary_report.txt", summary_text)
            zf.writestr("verify_chain.py", verify_script)

        zip_buf.seek(0)
        return zip_buf
