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
                    "asset_id": str(ev.get("record_id", "EX-204")).replace("OP-ALERT-", ""),
                    "cycle_id": 1811,
                    "action": et,
                    "operator_user_id": ev.get("recorded_by", "operator@contractor.example.test"),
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
        Builds monotonic illustrative cycle observations (1665 -> 1811 -> 1826)
        grounded in UCI Hydraulic sensor profiles, clearly marked as simulated demo data.
        """
        anchor = datetime(2024, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
        obs_1665 = CausalObservationInput(
            tenant_id=tenant_id,
            asset_id=asset_id,
            cycle_id=1665,
            event_time=anchor,
            ingestion_time=anchor + timedelta(seconds=2),
            available_time=anchor + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="PS1", value=155.0, unit="bar", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="FS1", value=19.2, unit="L/min", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="TS1", value=34.0, unit="degC", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
            ],
            is_simulated=True,
        )

        t_1811 = anchor + timedelta(minutes=146)
        obs_1811 = CausalObservationInput(
            tenant_id=tenant_id,
            asset_id=asset_id,
            cycle_id=1811,
            event_time=t_1811,
            ingestion_time=t_1811 + timedelta(seconds=2),
            available_time=t_1811 + timedelta(seconds=5),
            channels=[
                ChannelReading(channel="PS1", value=145.0, unit="bar", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="FS1", value=17.5, unit="L/min", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
                ChannelReading(channel="TS1", value=37.5, unit="degC", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
            ],
            independent_inspection_present=False,
            is_simulated=True,
        )
        return [obs_1665, obs_1811]

    def evaluate_replay(
        self,
        tenant_id: str = "TEN-DEMO-YARD-01",
        asset_id: str = "EX-204",
        cutoff_cycle: int = 1811,
        scenario_id: str = "SCENARIO_A",
        user_role: str = "INSURER_REVIEWER",
        insurer_id: str = "INS-DEMO-01",
    ) -> DecisionRecordResponse:
        """
        Reconstructs evidence knowable strictly up to cutoff_cycle (1665 -> 1811 -> 1826 illustrative monotonic index).
        Evaluates all 3 proposed actions independently using AuthorityEngine.
        Scenario A and Scenario A2 are immutable and never altered by live operator clicks.
        """
        sc_upper = scenario_id.upper()
        if sc_upper == "SCENARIO_B":
            return self._evaluate_scenario_b(tenant_id, asset_id if asset_id != "EX-204" else "EX-117", cutoff_cycle, insurer_id)
        if sc_upper == "SCENARIO_C":
            return self._evaluate_scenario_c(tenant_id, asset_id, cutoff_cycle, insurer_id)

        is_alt = sc_upper == "SCENARIO_A2"
        observations = self._build_scenario_observations(tenant_id, asset_id, scenario_id)

        # Cutoff timestamp derived from monotonic cycle offset
        anchor = datetime(2024, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
        cutoff_time = anchor + timedelta(minutes=max(0, cutoff_cycle - 1665)) + timedelta(seconds=10)

        baseline = BaselineRecord(
            baseline_id="BL-DEMO-1665",
            asset_id=asset_id,
            tenant_id=tenant_id,
            baseline_origin="Handover measurement log (Demo Rental Yard)",
            operating_regime="Standard cyclic bench test (illustrative)",
            baseline_version="BL-v1",
            validity_status=BaselineValidityStatus.UNVERIFIED_STABILITY,
            drift_status="UNKNOWN",
            stable_cycles_observed=10,
            independently_verified=False,
        )

        trajectory: List[TrajectoryEvent] = [
            TrajectoryEvent(
                timestamp_utc="2024-01-01T09:00:00Z",
                cycle_id=1665,
                event_type="HANDOVER_MEASUREMENT",
                title="Recorded Handover Measurements (Illustrative Cycle 1665)",
                detail="Observed PS1: 155.0 bar, FS1: 19.2 L/min, TS1: 34.0 °C via single PLC gateway. Not independently verified as full machine health.",
                status="RECORDED",
                evidence_sha256="53418536ae968dc51d46b7a0b5a3fa7166113bdf2d0014a4b49195b0042da09c",
                provenance_group="PLC_GATEWAY_01",
            )
        ]

        if cutoff_cycle >= 1811:
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2024-01-01T11:26:00Z",
                    cycle_id=1811,
                    event_type="TELEMETRY_DEVIATION",
                    title="Hydraulic Pressure & Flow Deviation (Illustrative Cycle 1811)",
                    detail="Observed PS1=145.0 bar, FS1=17.5 L/min, TS1=37.5 °C. Consistent with possible internal leak (unconfirmed; single gateway source).",
                    status="DEVIATION",
                    evidence_sha256="8f3b1409ae221dc51d46b7a0b5a3fa7166113bdf2d0014a4b49195b0042dc012",
                    provenance_group="PLC_GATEWAY_01",
                )
            )
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2024-01-01T11:28:15Z",
                    cycle_id=1811,
                    event_type="OPERATOR_DECISION",
                    title=f"Operator Operational Decision ({'Scenario A2' if is_alt else 'Scenario A'})",
                    detail=(
                        "Simulated alternative: Operator clicked [ Raise service request ]. Execution not confirmed."
                        if is_alt
                        else "Simulated baseline: Operator clicked [ Dismiss alert ]. No independent execution confirmation."
                    ),
                    status="REQUESTED" if is_alt else "DISMISSED",
                    evidence_sha256="e112ab89124430198ca128091244fa781299ab124800114a4b49195b0042dc11",
                    provenance_group="CAB_UI_SIMULATED",
                )
            )

        later_outcome = "UNKNOWN"
        if cutoff_cycle >= 1826:
            later_outcome = "SIMULATED_OUTCOME: Post-cutoff pump seizure reported at Cycle 1826 (not an evaluation input)."
            trajectory.append(
                TrajectoryEvent(
                    timestamp_utc="2024-01-01T11:41:00Z",
                    cycle_id=1826,
                    event_type="OUTCOME_EVENT",
                    title="Subsequent Outcome Event (Illustrative Cycle 1826)",
                    detail="Simulated outcome: Pump failure reported. Recorded strictly as later outcome; excluded from Cycle 1811 evaluation.",
                    status="SIMULATED_OUTCOME",
                    evidence_sha256="9900ab124400114a4b49195b0042da09c77113bdf2d0014a4b49195b0042da09",
                    provenance_group="POST_EVENT_LOG",
                )
            )

        # Evaluate all 3 proposed actions at cutoff_time (strictly before Cycle 1826 outcome)
        eval_cutoff_cycle = min(cutoff_cycle, 1811)
        eval_cutoff_time = anchor + timedelta(minutes=max(0, eval_cutoff_cycle - 1665)) + timedelta(seconds=10)

        action_summaries: List[ActionVerdictSummary] = []
        primary_record = None
        for act in (
            ProposedActionType.INSPECT_PUMP,
            ProposedActionType.REPLACE_PUMP,
            ProposedActionType.CONTINUE_OPERATION,
        ):
            res = self.engine.evaluate(
                ActionEvaluationRequest(
                    tenant_id=tenant_id,
                    asset_id=asset_id,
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
            if act == ProposedActionType.INSPECT_PUMP:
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
            "tenant_id": tenant_id,
            "asset_id": asset_id,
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
            case_id="CASE-DEMO-204",
            asset_id=asset_id,
            tenant_id=tenant_id,
            operator_id="OP-DEMO-01",
            insurer_id=insurer_id,
            policy_number="POL-DEMO-8812",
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
                "lotew_evaluator": "Lotew Core Authority Engine v2.0",
                "operational_owner": "Demo Contractor Ltd (Site Operator)",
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
        """Scenario B (A08): Reassessment as evidence expires without new readings (1100 -> 1103 -> 1108 -> 1112)."""
        anchor = datetime(2024, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
        obs = [
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, cycle_id=1100,
                event_time=anchor, ingestion_time=anchor, available_time=anchor,
                channels=[ChannelReading(channel="PS1", value=154.5, unit="bar"), ChannelReading(channel="FS1", value=19.1, unit="L/min"), ChannelReading(channel="TS1", value=33.5, unit="degC")],
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, cycle_id=1112,
                event_time=anchor + timedelta(minutes=20), ingestion_time=anchor + timedelta(minutes=20), available_time=anchor + timedelta(minutes=20),
                channels=[ChannelReading(channel="PS1", value=154.2, unit="bar"), ChannelReading(channel="FS1", value=19.0, unit="L/min"), ChannelReading(channel="TS1", value=33.6, unit="degC")],
            ),
        ]
        # At 1108, 2 hours simulated gap triggers TTL expiry
        eval_time = anchor + (timedelta(hours=2) if cutoff_cycle == 1108 else timedelta(minutes=21 if cutoff_cycle >= 1112 else 3))
        baseline = BaselineRecord(
            baseline_id="BL-DEMO-1100", asset_id=asset_id, tenant_id=tenant_id,
            baseline_origin="Verified bench", operating_regime="Standard",
            validity_status=BaselineValidityStatus.VERIFIED, independently_verified=True,
        )
        res = self.engine.evaluate(
            ActionEvaluationRequest(
                tenant_id=tenant_id, asset_id=asset_id, proposed_action=ProposedActionType.CONTINUE_OPERATION,
                cutoff_time=eval_time, cutoff_cycle=cutoff_cycle, observations=obs, baseline=baseline,
            ),
            record_id=f"DR-SCENARIO_B-CONT-{cutoff_cycle}",
        )
        return DecisionRecordResponse(
            decision_id=res.record_id, case_id="CASE-DEMO-B", asset_id=asset_id, tenant_id=tenant_id,
            insurer_id=insurer_id, scenario_id="SCENARIO_B", cutoff_cycle=cutoff_cycle,
            cutoff_time_utc=eval_time.isoformat(), is_simulated=True,
            proposed_action=res.proposed_action, evidence_available=res.evidence_available,
            missing_evidence=res.missing_evidence, required_standard=res.required_standard,
            verdict=res.verdict.value, rationale=res.rationale, decision_owner=res.decision_owner,
            later_outcome="UNKNOWN", what_would_change_this=res.what_would_change_this,
            evaluations_by_action=[ActionVerdictSummary(
                proposed_action=res.proposed_action, required_standard=res.required_standard,
                verdict=res.verdict.value, rationale=res.rationale, missing_evidence=res.missing_evidence,
                what_would_change_this=res.what_would_change_this, does_not_authorize_operation=res.does_not_authorize_operation,
            )],
            reconstructed_trajectory=[TrajectoryEvent(
                timestamp_utc=eval_time.isoformat(), cycle_id=cutoff_cycle, event_type="TELEMETRY_DEVIATION",
                title=f"Scenario B Cutoff Cycle {cutoff_cycle}", detail=res.rationale, status="RECORDED",
            )],
            canonical_data_sha256=res.canonical_data_sha256, block_hash=res.block_hash, previous_hash=res.previous_hash, block_index=1,
        )

    def _evaluate_scenario_c(self, tenant_id: str, asset_id: str, cutoff_cycle: int, insurer_id: str) -> DecisionRecordResponse:
        """Scenario C (A02/A04): Missing PS1 channel (1900) -> abrupt unconfirmed drop (1903) -> 2nd source corroboration (1904)."""
        anchor = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        obs = [
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, cycle_id=1900,
                event_time=anchor, ingestion_time=anchor, available_time=anchor,
                channels=[
                    ChannelReading(channel="PS1", value=None, unit="bar", is_fault=True, fault_code="0xE1_DISCONNECT"),
                    ChannelReading(channel="FS1", value=19.3, unit="L/min"),
                    ChannelReading(channel="TS1", value=34.1, unit="degC"),
                ],
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, cycle_id=1903,
                event_time=anchor + timedelta(minutes=3), ingestion_time=anchor + timedelta(minutes=3), available_time=anchor + timedelta(minutes=3),
                channels=[
                    ChannelReading(channel="PS1", value=139.0, unit="bar", provenance_group="PLC_GATEWAY_01", corroboration_status="UNCONFIRMED"),
                    ChannelReading(channel="FS1", value=19.2, unit="L/min", provenance_group="PLC_GATEWAY_01"),
                    ChannelReading(channel="TS1", value=34.0, unit="degC", provenance_group="PLC_GATEWAY_01"),
                ],
            ),
            CausalObservationInput(
                tenant_id=tenant_id, asset_id=asset_id, cycle_id=1904,
                event_time=anchor + timedelta(minutes=4), ingestion_time=anchor + timedelta(minutes=4), available_time=anchor + timedelta(minutes=4),
                channels=[
                    ChannelReading(channel="PS1", value=139.4, unit="bar", provenance_group="INDEPENDENT_HC_02", corroboration_status="CORROBORATED_SUPPORT"),
                    ChannelReading(channel="FS1", value=19.2, unit="L/min", provenance_group="PLC_GATEWAY_01"),
                    ChannelReading(channel="TS1", value=34.0, unit="degC", provenance_group="PLC_GATEWAY_01"),
                ],
            ),
        ]
        eval_time = anchor + timedelta(minutes=max(0, cutoff_cycle - 1900), seconds=10)
        res = self.engine.evaluate(
            ActionEvaluationRequest(
                tenant_id=tenant_id, asset_id=asset_id, proposed_action=ProposedActionType.INSPECT_PUMP,
                cutoff_time=eval_time, cutoff_cycle=cutoff_cycle, observations=obs,
            ),
            record_id=f"DR-SCENARIO_C-INSP-{cutoff_cycle}",
        )
        return DecisionRecordResponse(
            decision_id=res.record_id, case_id="CASE-DEMO-C", asset_id=asset_id, tenant_id=tenant_id,
            insurer_id=insurer_id, scenario_id="SCENARIO_C", cutoff_cycle=cutoff_cycle,
            cutoff_time_utc=eval_time.isoformat(), is_simulated=True,
            proposed_action=res.proposed_action, evidence_available=res.evidence_available,
            missing_evidence=res.missing_evidence, required_standard=res.required_standard,
            verdict=res.verdict.value, rationale=res.rationale, decision_owner=res.decision_owner,
            later_outcome="UNKNOWN", what_would_change_this=res.what_would_change_this,
            evaluations_by_action=[ActionVerdictSummary(
                proposed_action=res.proposed_action, required_standard=res.required_standard,
                verdict=res.verdict.value, rationale=res.rationale, missing_evidence=res.missing_evidence,
                what_would_change_this=res.what_would_change_this, does_not_authorize_operation=res.does_not_authorize_operation,
            )],
            reconstructed_trajectory=[TrajectoryEvent(
                timestamp_utc=eval_time.isoformat(), cycle_id=cutoff_cycle, event_type="TELEMETRY_DEVIATION",
                title=f"Scenario C Cutoff Cycle {cutoff_cycle}", detail=res.rationale, status="RECORDED",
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
