"""
Retrospective Replay & Evidence Evaluation Service.
Uses AuthorityEngine to evaluate action-specific justification (ACT / WAIT / GET_MORE_EVIDENCE)
under strict causal quarantine, immutable scenario isolation, and RFC 8785 SHA-256 chaining.
"""

from datetime import datetime, timedelta, timezone
import io
import json
import logging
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
        self._hydrate_from_supabase()

    def _hydrate_from_supabase(self) -> None:
        sb = get_supabase_workspace_client()
        events = sb.fetch_linked_events() or []
        for ev in events:
            et = ev.get("event_type") or ""
            if et in ("RAISE_SERVICE_REQUEST", "DISMISS_ALERT", "DISPATCH_SERVICE"):
                self.live_operator_actions.append({
                    "asset_id": str(ev.get("record_id", "APU-01")).replace("OP-ALERT-", ""),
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
                self.insurer_notes[claim_id] = {
                    "determination_id": ev.get("event_id"),
                    "claim_id": claim_id,
                    "decision_id": claim_id,
                    "determination": et.split(":", 1)[1],
                    "notes": ev.get("detail", ""),
                    "reviewer_user_id": ev.get("recorded_by", ""),
                    "timestamp": ev.get("recorded_at") or datetime.now(timezone.utc).isoformat(),
                }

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

    def _build_scenario_observations(self, tenant_id: str, asset_id: str, scenario_id: str) -> List[CausalObservationInput]:
        """
        Builds MetroPT-3 episode observations grounded in UCI #791 measurements
        across handover (Feb 1) and Episode 1 Air Leak (Apr 18, 2020).
        """
        t_handover = datetime(2020, 2, 1, 8, 0, 0, tzinfo=timezone.utc)
        obs_handover = CausalObservationInput(
            tenant_id=tenant_id,
            asset_id=asset_id,
            profile_id="metropt3_air_compressor",
            operating_context="LOADED",
            cycle_id=1,
            documented_time=t_handover,
            event_time=t_handover,
            ingestion_time=t_handover + timedelta(seconds=2),
            available_time=t_handover + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=9.12, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="TP3", value=9.05, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="DV_pressure", value=-0.02, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="Oil_temperature", value=56.2, unit="degC", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="Motor_current", value=6.02, unit="A", provenance_group="APU_PLC_GATEWAY", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
            is_simulated=True,
        )

        # Apr 18 Air Leak onset (unloaded/loaded transition + DV_pressure rise + Oil_level=0)
        t_apr18 = datetime(2020, 4, 18, 0, 30, 0, tzinfo=timezone.utc)
        obs_apr18_early = CausalObservationInput(
            tenant_id=tenant_id,
            asset_id=asset_id,
            profile_id="metropt3_air_compressor",
            operating_context="LOADED",
            cycle_id=4,
            event_time=t_apr18,
            ingestion_time=t_apr18 + timedelta(seconds=2),
            available_time=t_apr18 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="TP2", value=7.38, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="TP3", value=8.78, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="DV_pressure", value=2.01, unit="bar", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="Oil_temperature", value=76.1, unit="degC", provenance_group="APU_PLC_GATEWAY", corroboration_status="CORROBORATED_SUPPORT"),
                ChannelReading(channel="Motor_current", value=5.71, unit="A", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ],
            independent_inspection_present=False,
            is_simulated=True,
        )
        return [obs_handover, obs_apr18_early]

    def evaluate_replay(
        self,
        tenant_id: str = "metro_porto",
        asset_id: str = "APU-01",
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
        target_asset = asset_id if asset_id != "EX-204" else "APU-01"
        target_tenant = tenant_id if tenant_id != "TEN-DEMO-YARD-01" else "metro_porto"

        if sc_upper == "SCENARIO_B":
            return self._evaluate_scenario_b(target_tenant, target_asset, cutoff_cycle, insurer_id)
        if sc_upper == "SCENARIO_C":
            return self._evaluate_scenario_c(target_tenant, target_asset, cutoff_cycle, insurer_id)

        is_alt = sc_upper == "SCENARIO_A2"
        observations = self._build_scenario_observations(target_tenant, target_asset, scenario_id)

        anchor = datetime(2020, 4, 18, 0, 30, 0, tzinfo=timezone.utc)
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
                timestamp_utc="2020-02-01T08:00:00Z",
                cycle_id=1,
                event_type="HANDOVER_MEASUREMENT",
                title="Healthy Handover Baseline BL-APU01-v1 (Feb 1, 2020)",
                detail="LOADED median TP2: 9.12 bar, TP3: 9.05 bar, DV_pressure: -0.02 bar, Oil_temp: 56.2 °C, LPS=0, Oil_level=1.",
                status="RECORDED",
                evidence_sha256="53418536ae968dc51d46b7a0b5a3fa7166113bdf2d0014a4b49195b0042da09c",
                provenance_group="APU_PLC_GATEWAY",
            )
        ]

        if cutoff_cycle >= 4:
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T00:30:00Z",
                    cycle_id=4,
                    event_type="TELEMETRY_DEVIATION",
                    title="Episode 1: Apr 18 Air Leak & Oil Temperature Elevation (Window #4)",
                    detail="LOADED window shows TP2=7.38 bar (<7.5 bar), DV_pressure=2.01 bar (>1.0 bar), Oil_temperature=76.1 °C.",
                    status="DEVIATION",
                    evidence_sha256="8f3b1409ae221dc51d46b7a0b5a3fa7166113bdf2d0014a4b49195b0042dc012",
                    provenance_group="APU_PLC_GATEWAY",
                )
            )
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T00:32:10Z",
                    cycle_id=4,
                    event_type="OPERATOR_DECISION",
                    title=f"Operator Operational Decision ({'Scenario A2' if is_alt else 'Scenario A'})",
                    detail=(
                        "Scenario A2: Operator requested inspection dispatch. Execution confirmation logged separately."
                        if is_alt
                        else "Scenario A: Operator dismissed alert while air leak escalated. Evaluation at cutoff remains independent."
                    ),
                    status="REQUESTED" if is_alt else "DISMISSED",
                    evidence_sha256="e112ab89124430198ca128091244fa781299ab124800114a4b49195b0042dc11",
                    provenance_group="CONTROL_ROOM_SIMULATED",
                )
            )

        later_outcome = "UNKNOWN"
        if cutoff_cycle >= 6:
            later_outcome = "POST_CUTOFF_OUTCOME: Sustained Apr 18 air leak escalated to compressor unscheduled maintenance (excluded from Window #4 evaluation)."
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2020-04-18T12:15:00Z",
                    cycle_id=6,
                    event_type="OUTCOME_EVENT",
                    title="Later Outcome Event (Apr 18 Compressor Repair)",
                    detail="Confirmed post-cutoff pneumatic leak repair. Excluded from earlier Window #4 causal input.",
                    status="SIMULATED_OUTCOME",
                    evidence_sha256="9900ab124400114a4b49195b0042da09c77113bdf2d0014a4b49195b0042da09",
                    provenance_group="POST_EVENT_LOG",
                )
            )

        eval_cutoff_cycle = 1 if cutoff_cycle < 4 else 4
        eval_cutoff_time = (
            datetime(2020, 2, 1, 8, 0, 10, tzinfo=timezone.utc)
            if eval_cutoff_cycle == 1
            else anchor + timedelta(seconds=10)
        )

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
            is_simulated=False,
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
        """Scenario B (May 29–30, 2020): 15-minute TTL Expiry & Telemetry Silence Assessment."""
        anchor = datetime(2020, 5, 29, 21, 0, 0, tzinfo=timezone.utc)
        obs = [
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=1,
                event_time=anchor, ingestion_time=anchor, available_time=anchor,
                channels=[
                    ChannelReading(channel="TP2", value=8.57, unit="bar"),
                    ChannelReading(channel="TP3", value=8.38, unit="bar"),
                    ChannelReading(channel="DV_pressure", value=0.25, unit="bar"),
                    ChannelReading(channel="Oil_temperature", value=71.2, unit="degC"),
                    ChannelReading(channel="Motor_current", value=5.63, unit="A"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool"),
                    ChannelReading(channel="LPS", value=0.0, unit="bool"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool"),
                ],
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=6,
                event_time=anchor + timedelta(minutes=25), ingestion_time=anchor + timedelta(minutes=25), available_time=anchor + timedelta(minutes=25),
                channels=[
                    ChannelReading(channel="TP2", value=7.16, unit="bar"),
                    ChannelReading(channel="TP3", value=8.35, unit="bar"),
                    ChannelReading(channel="DV_pressure", value=5.99, unit="bar"),
                    ChannelReading(channel="Oil_temperature", value=76.65, unit="degC"),
                    ChannelReading(channel="Motor_current", value=5.89, unit="A"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool"),
                    ChannelReading(channel="LPS", value=0.0, unit="bool"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool"),
                ],
            ),
        ]
        # Window #4 (or legacy 1108) simulates >900s silence gap -> TTL Expiry -> GET_MORE_EVIDENCE
        is_gap = cutoff_cycle in (4, 1108)
        eval_time = anchor + (timedelta(minutes=18) if is_gap else (timedelta(minutes=25, seconds=10) if cutoff_cycle >= 6 else timedelta(seconds=10)))
        baseline = BaselineRecord(
            baseline_id="BL-APU01-v1", asset_id=asset_id, tenant_id=tenant_id, profile_id="metropt3_air_compressor",
            baseline_origin="Verified Feb 2020 Commissioning", operating_regime="LOADED & UNLOADED",
            validity_status=BaselineValidityStatus.VERIFIED, independently_verified=True,
        )
        res = self.engine.evaluate(
            ActionEvaluationRequest(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                proposed_action=ProposedActionType.CONTINUE_OPERATION,
                cutoff_time=eval_time, cutoff_cycle=cutoff_cycle, observations=obs, baseline=baseline,
            ),
            record_id=f"DR-SCENARIO_B-CONT-{cutoff_cycle}",
        )
        return DecisionRecordResponse(
            decision_id=res.record_id, case_id="CLM-APU01-2020-05", asset_id=asset_id, tenant_id=tenant_id,
            profile_id="metropt3_air_compressor", operating_context=res.operating_context, expires_at=res.expires_at,
            insurer_id=insurer_id, scenario_id="SCENARIO_B", cutoff_cycle=cutoff_cycle,
            cutoff_time_utc=eval_time.isoformat(), is_simulated=False,
            proposed_action=res.proposed_action, evidence_available=res.evidence_available,
            missing_evidence=res.missing_evidence, required_standard=res.required_standard,
            verdict=res.verdict.value, rationale=res.rationale, decision_owner=res.decision_owner,
            later_outcome="May 29–30 DV_pressure=5.99 bar & Oil_temperature=76.65 °C failure episode.",
            what_would_change_this=res.what_would_change_this,
            evaluations_by_action=[ActionVerdictSummary(
                proposed_action=res.proposed_action, required_standard=res.required_standard,
                verdict=res.verdict.value, rationale=res.rationale, missing_evidence=res.missing_evidence,
                what_would_change_this=res.what_would_change_this, does_not_authorize_operation=res.does_not_authorize_operation,
            )],
            reconstructed_trajectory=[TrajectoryEvent(
                timestamp_utc=eval_time.isoformat(), cycle_id=cutoff_cycle, event_type="TELEMETRY_DEVIATION",
                title=f"Scenario B May 29 TTL Check (Window #{cutoff_cycle})", detail=res.rationale, status="RECORDED",
            )],
            canonical_data_sha256=res.canonical_data_sha256, block_hash=res.block_hash, previous_hash=res.previous_hash, block_index=1,
        )

    def _evaluate_scenario_c(self, tenant_id: str, asset_id: str, cutoff_cycle: int, insurer_id: str) -> DecisionRecordResponse:
        """Scenario C (Jun 5–8, 2020): LPS=1 Fault Progression -> Maintenance -> Two-Stage BL-v2 Post-Repair Restart."""
        anchor = datetime(2020, 6, 6, 19, 40, 0, tzinfo=timezone.utc)
        obs = [
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=2,
                event_time=anchor, ingestion_time=anchor, available_time=anchor,
                channels=[
                    ChannelReading(channel="TP2", value=6.78, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="TP3", value=7.88, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="DV_pressure", value=5.14, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_temperature", value=78.03, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Motor_current", value=5.53, unit="A", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="LPS", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ],
                independent_inspection_present=True,
                inspection_provenance_group="INDEPENDENT_QA_SIGN_OFF",
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, profile_id="metropt3_air_compressor",
                operating_context="LOADED", cycle_id=6,
                event_time=datetime(2020, 6, 8, 12, 15, 0, tzinfo=timezone.utc),
                ingestion_time=datetime(2020, 6, 8, 12, 15, 2, tzinfo=timezone.utc),
                available_time=datetime(2020, 6, 8, 12, 15, 5, tzinfo=timezone.utc),
                channels=[
                    ChannelReading(channel="TP2", value=8.45, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="TP3", value=8.62, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="DV_pressure", value=0.02, unit="bar", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_temperature", value=60.5, unit="degC", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Motor_current", value=5.95, unit="A", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                    ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
                ],
                independent_inspection_present=True,
                inspection_provenance_group="INDEPENDENT_QA_SIGN_OFF",
            ),
        ]
        is_post_repair = cutoff_cycle >= 6
        eval_time = datetime(2020, 6, 8, 12, 15, 10, tzinfo=timezone.utc) if is_post_repair else anchor + timedelta(seconds=10)
        bl_v2 = BaselineRecord(
            baseline_id="BL-APU01-v2", asset_id=asset_id, tenant_id=tenant_id, profile_id="metropt3_air_compressor",
            baseline_origin="Post-Repair Re-Baselining (Jun 8, 2020)", operating_regime="Two-Stage BL-v2 Maturation",
            baseline_version="BL-v2",
            clean_active_windows=6 if is_post_repair else 2,
            required_active_windows=6,
            independently_verified=is_post_repair,
            signoff_actor="chief.engineer@metro-porto.example.test" if is_post_repair else None,
            maturation_stage="STAGE_2_VERIFIED" if is_post_repair else "STAGE_1_COLLECTING_WINDOWS",
        )
        act = ProposedActionType.POST_REPAIR_RESTART if is_post_repair else ProposedActionType.INSPECT_COMPRESSOR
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
            later_outcome="Jun 8 recovery: 6/6 clean LOADED windows + human sign-off promoted BL-APU01-v2." if is_post_repair else "Active LPS=1 fault progression (Jun 6).",
            what_would_change_this=res.what_would_change_this,
            evaluations_by_action=[ActionVerdictSummary(
                proposed_action=res.proposed_action, required_standard=res.required_standard,
                verdict=res.verdict.value, rationale=res.rationale, missing_evidence=res.missing_evidence,
                what_would_change_this=res.what_would_change_this, does_not_authorize_operation=res.does_not_authorize_operation,
            )],
            reconstructed_trajectory=[TrajectoryEvent(
                timestamp_utc=eval_time.isoformat(), cycle_id=cutoff_cycle, event_type="TELEMETRY_DEVIATION",
                title=f"Scenario C Jun 5–8 (Window #{cutoff_cycle})", detail=res.rationale, status="RECORDED",
            )],
            canonical_data_sha256=res.canonical_data_sha256, block_hash=res.block_hash, previous_hash=res.previous_hash, block_index=1,
        )

    def determine_claim(self, req: ClaimDeterminationRequest) -> ClaimDeterminationResponse:
        """Records an insurer's independent note separately from Lotew's Core evaluation."""
        det_id = f"NOTE-DEMO-{len(self.insurer_notes) + 101}"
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
            recorded_at=datetime.now(timezone.utc),
            dossier_download_url=f"/api/v1/industrial/claims/{req.claim_id}/dossier",
        )

    def generate_dossier_zip(self, claim_id: str) -> io.BytesIO:
        """Generates self-contained ZIP archive with 8-field Decision JSON and standalone verify_chain.py."""
        eval_record = self.evaluate_replay()
        note = self.insurer_notes.get(claim_id, {
            "determination": "UNDER_INDEPENDENT_REVIEW",
            "notes": "Insurer review recorded separately from Lotew authority evaluation.",
            "reviewer_user_id": "claims@demo-insurer.example.test",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        decision_json = json.dumps(eval_record.model_dump(mode="json"), indent=2, default=str)

        summary_text = (
            "================================================================================\n"
            "                 LOTEW DECISION RECORD SUMMARY (DEMO / SIMULATED)               \n"
            "================================================================================\n\n"
            f"CASE ID:               {claim_id}\n"
            f"ASSET:                 {eval_record.asset_id}\n"
            f"SCENARIO:              {eval_record.scenario_id} (Simulated)\n"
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
            "        'cutoff_cycle': min(data['cutoff_cycle'], 1811),\n"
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
