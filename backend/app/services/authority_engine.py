"""
Lotew Core Action-Specific Authority Engine.
Evaluates whether causal evidence available at cutoff_time justifies a specific proposed action
against a frozen, versioned ActionStandard (ACT / WAIT / GET_MORE_EVIDENCE / ENGINE_ERROR).
"""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

from ..models.authority import (
    ActionEvaluationRequest,
    ActionStandardRule,
    AuthorityVerdict,
    BaselineRecord,
    BaselineValidityStatus,
    CausalObservationInput,
    ChainVerificationEntry,
    ChainVerificationRequest,
    ChainVerificationResponse,
    DecisionRecord8Field,
    ProposedActionType,
)
from .dataset_profile_service import get_dataset_profile_service
from .operating_context import classify_operating_context

FROZEN_ACTION_STANDARDS: Dict[ProposedActionType, ActionStandardRule] = {
    ProposedActionType.INSPECT_COMPRESSOR: ActionStandardRule(
        action=ProposedActionType.INSPECT_COMPRESSOR,
        standard_id="STD-COMP-INSP-v1",
        version="1.0.0-provisional",
        profile_id="metropt3_air_compressor",
        provisional_status="PROVISIONAL_ILLUSTRATIVE",
        required_channels=["TP2", "TP3", "Oil_temperature", "Motor_current", "COMP"],
        freshness_max_cycles=90,
        freshness_ttl_seconds=900,
        requires_independent_inspection=False,
        requires_verified_baseline=False,
        blocks_act_on_active_alert=False,
        evaluation_rules={
            "tp2_min_bar": 7.5,
            "oil_temp_max_c": 75.0,
            "dv_pressure_max_bar": 1.0,
            "restrict_on_lps": False,
        },
        rule_source="PROVISIONAL_ILLUSTRATIVE (MetroPT-3 Inspect Compressor Standard)",
    ),
    ProposedActionType.CONTINUE_OPERATION: ActionStandardRule(
        action=ProposedActionType.CONTINUE_OPERATION,
        standard_id="STD-COMP-CONT-v1",
        version="1.0.0-provisional",
        profile_id="metropt3_air_compressor",
        provisional_status="PROVISIONAL_ILLUSTRATIVE",
        required_channels=["TP2", "TP3", "Oil_temperature", "Motor_current", "LPS", "Oil_level"],
        freshness_max_cycles=90,
        freshness_ttl_seconds=900,
        requires_independent_inspection=False,
        requires_verified_baseline=True,
        blocks_act_on_active_alert=True,
        evaluation_rules={
            "tp2_min_bar": 7.5,
            "oil_temp_max_c": 75.0,
            "dv_pressure_max_bar": 1.0,
            "restrict_on_lps": False,
        },
        rule_source="PROVISIONAL_ILLUSTRATIVE (Continue Operation · configurable 900s illustrative telemetry freshness limit)",
    ),
    ProposedActionType.POST_REPAIR_RESTART: ActionStandardRule(
        action=ProposedActionType.POST_REPAIR_RESTART,
        standard_id="STD-COMP-RESTART-v1",
        version="1.0.0-provisional",
        profile_id="metropt3_air_compressor",
        provisional_status="PROVISIONAL_ILLUSTRATIVE",
        required_channels=["TP2", "TP3", "Oil_temperature", "Motor_current", "LPS", "Oil_level"],
        freshness_max_cycles=90,
        freshness_ttl_seconds=900,
        requires_independent_inspection=True,
        requires_verified_baseline=True,
        blocks_act_on_active_alert=True,
        evaluation_rules={
            "tp2_min_bar": 7.5,
            "oil_temp_max_c": 75.0,
            "dv_pressure_max_bar": 1.0,
            "restrict_on_lps": False,
        },
        rule_source="PROVISIONAL_ILLUSTRATIVE (Return to Service · separate from Baseline v2 validation)",
    ),
    ProposedActionType.ISOLATE_OR_REPAIR: ActionStandardRule(
        action=ProposedActionType.ISOLATE_OR_REPAIR,
        standard_id="STD-COMP-REPAIR-v1",
        version="1.0.0-provisional",
        profile_id="metropt3_air_compressor",
        provisional_status="PROVISIONAL_ILLUSTRATIVE",
        required_channels=["TP2", "Oil_temperature", "DV_pressure", "LPS", "Oil_level"],
        freshness_max_cycles=90,
        freshness_ttl_seconds=900,
        requires_independent_inspection=True,
        requires_verified_baseline=False,
        blocks_act_on_active_alert=False,
        evaluation_rules={
            "tp2_critical_min_bar": 7.0,
            "oil_temp_max_c": 75.0,
            "dv_pressure_max_bar": 1.0,
            "restrict_on_lps": False,
        },
        rule_source="PROVISIONAL_ILLUSTRATIVE (Perform Repair · Corroborated Critical Fault Standard)",
    ),
    # Legacy Hydraulic ActionStandards preserved for backwards compatibility & A01-A10 compliance suite
    ProposedActionType.INSPECT_PUMP: ActionStandardRule(
        action=ProposedActionType.INSPECT_PUMP,
        standard_id="STD-INSP-v1",
        version="1.0.0",
        profile_id="uci_hydraulic_test_bench",
        provisional_status="CONFIRMED",
        required_channels=["PS1", "FS1"],
        freshness_max_cycles=10,
        freshness_ttl_seconds=3600,
        requires_independent_inspection=False,
        requires_verified_baseline=False,
        blocks_act_on_active_alert=False,
        evaluation_rules={"ps1_inspect_min_bar": 150.0, "fs1_inspect_min_lmin": 18.5},
        rule_source="ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3)",
    ),
    ProposedActionType.REPLACE_PUMP: ActionStandardRule(
        action=ProposedActionType.REPLACE_PUMP,
        standard_id="STD-REPL-v1",
        version="1.0.0",
        profile_id="uci_hydraulic_test_bench",
        provisional_status="CONFIRMED",
        required_channels=["PS1", "FS1"],
        freshness_max_cycles=10,
        freshness_ttl_seconds=3600,
        requires_independent_inspection=True,
        requires_verified_baseline=False,
        blocks_act_on_active_alert=False,
        evaluation_rules={"ps1_replace_min_bar": 146.0, "fs1_replace_min_lmin": 18.0, "consecutive_cycles": 4},
        rule_source="ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3)",
    ),
}

HYDRAULIC_CONTINUE_STANDARD = ActionStandardRule(
    action=ProposedActionType.CONTINUE_OPERATION,
    standard_id="STD-CONT-v1",
    version="1.0.0",
    profile_id="uci_hydraulic_test_bench",
    provisional_status="CONFIRMED",
    required_channels=["PS1", "FS1", "TS1"],
    freshness_max_cycles=10,
    freshness_ttl_seconds=3600,
    requires_independent_inspection=False,
    requires_verified_baseline=True,
    blocks_act_on_active_alert=True,
    evaluation_rules={"ps1_inspect_min_bar": 150.0, "fs1_inspect_min_lmin": 18.5},
    rule_source="ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3)",
)


def canonical_json_bytes(payload: Dict) -> bytes:
    """Deterministic RFC 8785-style canonical JSON serialization."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def compute_decision_hashes(record_payload: Dict, previous_hash: str) -> Tuple[str, str]:
    """Returns (canonical_data_sha256, block_hash)."""
    c_bytes = canonical_json_bytes(record_payload)
    canonical_sha256 = hashlib.sha256(c_bytes).hexdigest()
    block_hash = hashlib.sha256(c_bytes + previous_hash.encode("utf-8")).hexdigest()
    return canonical_sha256, block_hash


def extract_canonical_hash_payload(rec: DecisionRecord8Field) -> Dict:
    """
    Semantic & provenance fields sealed into the immutable decision digest.
    Later outcome events are appended separately and do NOT alter this sealed payload.
    """
    return {
        "record_id": rec.record_id,
        "tenant_id": rec.tenant_id,
        "asset_id": rec.asset_id,
        "cutoff_cycle": rec.cutoff_cycle,
        "engine_version": rec.engine_version,
        "proposed_action": rec.proposed_action,
        "evidence_available": rec.evidence_available,
        "missing_evidence": rec.missing_evidence,
        "required_standard": rec.required_standard,
        "verdict": rec.verdict.value,
        "rationale": rec.rationale,
        "decision_owner": rec.decision_owner,
    }


def evaluate_baseline_validity(
    baseline: Optional[BaselineRecord],
    repair_occurred: bool = False,
) -> BaselineRecord:
    """
    A03: Stability alone (e.g. 10 clean cycles) never establishes verified mechanical health.
    Unknown drift stays UNKNOWN; repair triggers REVIEW_REQUIRED.
    """
    if baseline is None:
        return BaselineRecord(
            baseline_id="BL-NONE",
            asset_id="UNKNOWN",
            tenant_id="UNKNOWN",
            baseline_origin="UNSPECIFIED",
            operating_regime="UNKNOWN",
            validity_status=BaselineValidityStatus.UNVERIFIED_STABILITY,
            drift_status="UNKNOWN",
            stable_cycles_observed=0,
            independently_verified=False,
        )

    updated = baseline.model_copy(deep=True)
    is_post_repair_v2 = ("v2" in updated.baseline_version.lower()) or ("post-repair" in updated.baseline_origin.lower())
    if repair_occurred:
        updated.validity_status = BaselineValidityStatus.REVIEW_REQUIRED
        updated.independently_verified = False
        updated.clean_active_windows = 0
        updated.maturation_stage = "STAGE_1_COLLECTING_WINDOWS"
        updated.drift_status = "UNKNOWN_POST_REPAIR"
    elif is_post_repair_v2:
        # Candidate Baseline v2 stays pending review until all 4 conditions are met:
        # 1) intervention documented, 2) sufficient comparable post-intervention telemetry (6 windows / 30m),
        # 3) applicable inspection/verification requirements satisfied, 4) authorized technical sign-off.
        if updated.clean_active_windows < updated.required_active_windows:
            updated.validity_status = BaselineValidityStatus.UNVERIFIED_STABILITY
            updated.maturation_stage = "STAGE_1_COLLECTING_WINDOWS"
        elif (
            not updated.intervention_documented
            or not updated.inspection_requirements_satisfied
            or not updated.independently_verified
            or not updated.signoff_actor
        ):
            updated.validity_status = BaselineValidityStatus.REVIEW_REQUIRED
            updated.maturation_stage = "STAGE_2_AWAITING_SIGNOFF"
        else:
            updated.validity_status = BaselineValidityStatus.VERIFIED
            updated.maturation_stage = "STAGE_2_VERIFIED"
    elif not updated.independently_verified:
        updated.validity_status = BaselineValidityStatus.UNVERIFIED_STABILITY
        updated.maturation_stage = "UNVERIFIED"
        if updated.drift_status in ("0", "0.0", "ZERO"):
            updated.drift_status = "UNKNOWN"
    else:
        updated.validity_status = BaselineValidityStatus.VERIFIED
        updated.maturation_stage = "STAGE_2_VERIFIED"
    return updated


class AuthorityEngine:
    """Deterministic action-specific evaluator."""

    def __init__(self, genesis_hash: str = "7f8b92c48100ae981744bc7a10992381992014ff912a781994cba012a91284ba"):
        self.genesis_hash = genesis_hash

    @staticmethod
    def filter_causal_observations(
        observations: List[CausalObservationInput],
        tenant_id: str,
        asset_id: str,
        cutoff_time: datetime,
        cutoff_cycle: int,
    ) -> List[CausalObservationInput]:
        """A01 & A10: Strictly isolate tenant, asset, and observations available_time <= cutoff_time."""
        causal = [
            obs
            for obs in observations
            if obs.tenant_id == tenant_id
            and obs.asset_id == asset_id
            and obs.available_time <= cutoff_time
            and obs.cycle_id <= cutoff_cycle
        ]
        return sorted(causal, key=lambda o: (o.cycle_id, o.available_time))

    def evaluate(
        self,
        req: ActionEvaluationRequest,
        previous_hash: Optional[str] = None,
        block_index: int = 1,
        record_id: Optional[str] = None,
    ) -> DecisionRecord8Field:
        now = req.cutoff_time or datetime.now(timezone.utc)
        prev_hash = previous_hash or self.genesis_hash

        # Resolve dataset profile deterministically (explicit profile_id -> channels -> asset registry)
        inferred_channels = {
            c.channel for obs in req.observations for c in obs.channels
        }
        if req.profile_id:
            profile_id = req.profile_id
        elif req.proposed_action in (ProposedActionType.INSPECT_PUMP, ProposedActionType.REPLACE_PUMP) or (
            "PS1" in inferred_channels and "TP2" not in inferred_channels
        ):
            profile_id = "uci_hydraulic_test_bench"
        else:
            profile_id = get_dataset_profile_service().get_profile_for_asset(req.asset_id).profile_id

        if req.proposed_action == ProposedActionType.CONTINUE_OPERATION and profile_id == "uci_hydraulic_test_bench":
            std = HYDRAULIC_CONTINUE_STANDARD
        else:
            std = FROZEN_ACTION_STANDARDS[req.proposed_action]

        ttl_seconds = req.ttl_seconds if req.ttl_seconds is not None else std.freshness_ttl_seconds
        rec_id = record_id or f"DR-{req.asset_id}-{req.proposed_action.value[:4]}-{req.cutoff_cycle}"

        # A10: Technical failure must never be interpreted as ACT
        if req.simulate_engine_failure:
            return self._build_record(
                rec_id=rec_id,
                req=req,
                std=std,
                profile_id=profile_id,
                verdict=AuthorityVerdict.ENGINE_ERROR,
                rationale="Evaluation engine technical failure. No authority verdict established; not ACT.",
                available=[],
                missing=["ENGINE_AVAILABILITY"],
                what_would_change="Restore evaluation engine service and re-run causal evaluation.",
                does_not_authorize=True,
                independent_sources=0,
                fault_channels=[],
                prev_hash=prev_hash,
                block_index=block_index,
                evaluated_at=now,
            )

        causal_obs = self.filter_causal_observations(
            req.observations,
            tenant_id=req.tenant_id,
            asset_id=req.asset_id,
            cutoff_time=now,
            cutoff_cycle=req.cutoff_cycle,
        )

        if not causal_obs:
            return self._build_record(
                rec_id=rec_id,
                req=req,
                std=std,
                profile_id=profile_id,
                verdict=AuthorityVerdict.GET_MORE_EVIDENCE,
                rationale="No causal observations available for this tenant/asset at or before cutoff_time.",
                available=[],
                missing=["CAUSAL_TELEMETRY_OBSERVATIONS"],
                what_would_change="Ingest qualified observations with available_time <= cutoff_time.",
                does_not_authorize=True,
                independent_sources=0,
                fault_channels=[],
                prev_hash=prev_hash,
                block_index=block_index,
                evaluated_at=now,
            )

        latest = causal_obs[-1]

        # A08: Freshness / time expiry check even without a new sensor reading
        age_seconds = (now - latest.available_time).total_seconds()
        cycle_gap = req.cutoff_cycle - latest.cycle_id
        is_expired = age_seconds > ttl_seconds or cycle_gap > std.freshness_max_cycles

        # A02 & A04: Exclude fault channels while preserving usable channels
        usable_channels: Dict[str, Any] = {}
        fault_channels: List[str] = []
        provenance_groups = set()
        for ch in latest.channels:
            if ch.is_fault or ch.value is None:
                fault_channels.append(f"{ch.channel}({ch.fault_code or 'FAULT'})")
            else:
                usable_channels[ch.channel] = ch
                provenance_groups.add(ch.provenance_group)

        if latest.independent_inspection_present and latest.inspection_provenance_group:
            provenance_groups.add(latest.inspection_provenance_group)

        # Operating context classification
        channel_value_map = {
            ch.channel: {"value": ch.value, "is_fault": ch.is_fault}
            for ch in latest.channels
        }
        ctx = classify_operating_context(
            channel_values=channel_value_map,
            profile_id=profile_id,
            gap_threshold_seconds=60.0 if profile_id == "metropt3_air_compressor" else 10.0,
            supplied_context=latest.operating_context,
        )
        effective_context = ctx.operating_context

        # Reject invalid cross-context comparison when a single-mode baseline explicitly excludes the current context
        regime_upper = (req.baseline.operating_regime or "").upper() if req.baseline else ""
        if (
            req.baseline is not None
            and regime_upper == "LOADED_ONLY"
            and effective_context in ("UNLOADED", "OFFLINE", "STARTUP")
            and std.requires_verified_baseline
        ):
            missing_evidence_cross = [f"MATCHING_OPERATING_CONTEXT (baseline={regime_upper}, current={effective_context})"]
        else:
            missing_evidence_cross = []

        sim_suffix = " [SIMULATED]" if latest.is_simulated else ""
        evidence_available = [
            f"{k}={v.value} {v.unit} [group={v.provenance_group}, {v.corroboration_status}]{sim_suffix}"
            for k, v in usable_channels.items()
        ]
        evidence_available.append(f"OperatingContext={effective_context} [{ctx.provenance}] ({ctx.rationale})")
        for op_sig in ctx.operational_signals:
            evidence_available.append(f"{op_sig}{sim_suffix}")
        if req.active_maintenance_hold:
            hold_tag = " [SIMULATED]" if req.maintenance_hold_is_simulated else ""
            evidence_available.append(
                f"ActiveMaintenanceHold=TRUE ({req.maintenance_hold_reason or 'Documented active maintenance hold'}){hold_tag}"
            )
        if latest.independent_inspection_present:
            evidence_available.append(
                f"Independent physical inspection [group={latest.inspection_provenance_group}]{sim_suffix}"
            )
        if req.state_confidence is not None:
            evidence_available.append(f"Descriptive state_confidence={req.state_confidence:.2f} (non-authoritative)")

        missing_evidence: List[str] = list(missing_evidence_cross)
        if is_expired:
            missing_evidence.append(
                f"FRESH_OBSERVATION (latest cycle={latest.cycle_id}, age={int(age_seconds)}s exceeds TTL {ttl_seconds}s)"
            )

        for req_ch in std.required_channels:
            if req_ch not in usable_channels:
                missing_evidence.append(f"VALID_CHANNEL:{req_ch}")

        if std.requires_independent_inspection:
            has_distinct_inspection = (
                latest.independent_inspection_present
                and latest.inspection_provenance_group is not None
                and latest.inspection_provenance_group not in {v.provenance_group for v in usable_channels.values()}
            )
            if not has_distinct_inspection:
                missing_evidence.append("INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)")

        baseline_checked = evaluate_baseline_validity(req.baseline)
        if std.requires_verified_baseline and baseline_checked.validity_status != BaselineValidityStatus.VERIFIED:
            is_v2_baseline = ("v2" in baseline_checked.baseline_version.lower()) or (
                "post-repair" in baseline_checked.baseline_origin.lower()
            )
            if is_v2_baseline:
                if not baseline_checked.intervention_documented:
                    missing_evidence.append("BASELINE_V2_INTERVENTION_DOCUMENTED")
                if baseline_checked.clean_active_windows < baseline_checked.required_active_windows:
                    missing_evidence.append(
                        f"BASELINE_V2_STAGE_1_WINDOWS ({baseline_checked.clean_active_windows}/{baseline_checked.required_active_windows} clean active LOADED windows)"
                    )
                if not baseline_checked.inspection_requirements_satisfied:
                    missing_evidence.append("BASELINE_V2_INSPECTION_REQUIREMENTS")
                if not baseline_checked.independently_verified or not baseline_checked.signoff_actor:
                    missing_evidence.append("BASELINE_V2_STAGE_2_SIGNOFF (authorized technical sign-off required)")
            else:
                missing_evidence.append(f"VERIFIED_BASELINE (current={baseline_checked.validity_status.value})")

        expires_at: Optional[datetime] = None

        rules = std.evaluation_rules or {}
        tp2_min = float(rules.get("tp2_min_bar", 7.5))
        tp2_crit = float(rules.get("tp2_critical_min_bar", 7.0))
        oil_max = float(rules.get("oil_temp_max_c", 75.0))
        dv_max = float(rules.get("dv_pressure_max_bar", 1.0))
        restrict_on_lps = bool(rules.get("restrict_on_lps", False))
        ps1_insp = float(rules.get("ps1_inspect_min_bar", 150.0))
        fs1_insp = float(rules.get("fs1_inspect_min_lmin", 18.5))
        ps1_repl = float(rules.get("ps1_replace_min_bar", 146.0))
        fs1_repl = float(rules.get("fs1_replace_min_lmin", 18.0))
        req_cycles = int(rules.get("consecutive_cycles", 4))

        effective_wait_restrictions = list(ctx.wait_restrictions)
        if restrict_on_lps and ctx.operational_signals:
            effective_wait_restrictions.extend(ctx.operational_signals)

        # Client rule #3: A documented active maintenance hold independently supports WAIT
        # for operational authorization even when telemetry has expired.
        if req.active_maintenance_hold and req.proposed_action in (
            ProposedActionType.CONTINUE_OPERATION,
            ProposedActionType.POST_REPAIR_RESTART,
        ):
            hold_tag = " [SIMULATED]" if req.maintenance_hold_is_simulated else ""
            hold_reason = req.maintenance_hold_reason or "Documented active maintenance hold"
            verdict = AuthorityVerdict.WAIT
            rationale = (
                f"Documented active maintenance hold ({hold_reason}){hold_tag} independently blocks "
                f"{req.proposed_action.value} under {std.standard_id}. WAIT does NOT authorize operation."
            )
            what_would_change = "Clear active maintenance hold and re-verify required telemetry/baseline."
            does_not_authorize = True
        elif missing_evidence:
            verdict = AuthorityVerdict.GET_MORE_EVIDENCE
            rationale = (
                f"Cannot establish {req.proposed_action.value} under {std.standard_id} v{std.version}: "
                f"missing {', '.join(missing_evidence)}."
            )
            what_would_change = f"Provide {', '.join(missing_evidence)}."
            does_not_authorize = True
        elif effective_context in ("SENSOR_GAP", "CONFLICTING") and profile_id == "metropt3_air_compressor":
            verdict = AuthorityVerdict.GET_MORE_EVIDENCE
            rationale = f"Compressor telemetry in {effective_context} state ({ctx.rationale}); fresh corroborated window required."
            missing_evidence.append("COMPLETE_CONTINUOUS_WINDOW" if effective_context == "SENSOR_GAP" else "UNCONFLICTED_OPERATING_CONTEXT")
            what_would_change = "Receive complete continuous telemetry rows with consistent PLC/sensor state and gap <= 60s."
            does_not_authorize = True
        elif req.proposed_action == ProposedActionType.INSPECT_PUMP:
            ps1_val = usable_channels["PS1"].value
            fs1_val = usable_channels["FS1"].value
            if (ps1_val is not None and ps1_val < ps1_insp) or (fs1_val is not None and fs1_val < fs1_insp):
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Fresh qualified readings (PS1={ps1_val} bar, FS1={fs1_val} L/min) satisfy "
                    f"{std.standard_id} for technical inspection. Corroboration from {len(provenance_groups)} "
                    "provenance group(s) is support, not proof."
                )
                what_would_change = "Readings returning within nominal band or channel fault invalidation."
                does_not_authorize = False
                expires_at = latest.available_time + timedelta(seconds=ttl_seconds)
            else:
                verdict = AuthorityVerdict.WAIT
                rationale = "Observed pressure and flow remain within reference range; inspection not currently indicated."
                what_would_change = f"PS1 < {ps1_insp} bar or FS1 < {fs1_insp} L/min on a qualified cycle."
                does_not_authorize = True
        elif req.proposed_action == ProposedActionType.REPLACE_PUMP:
            degraded_cycles = [
                o for o in causal_obs[-req_cycles:]
                if any(c.channel == "PS1" and not c.is_fault and (c.value or 999) < ps1_repl for c in o.channels)
                and any(c.channel == "FS1" and not c.is_fault and (c.value or 999) < fs1_repl for c in o.channels)
            ]
            if len(degraded_cycles) >= req_cycles:
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Sustained degradation across {len(degraded_cycles)} causal cycles plus independent "
                    f"physical inspection satisfies {std.standard_id} for component replacement."
                )
                what_would_change = "Contradictory post-repair calibration or invalidated inspection record."
                does_not_authorize = False
            else:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"Independent inspection present, but sustained replacement threshold ({req_cycles} cycles PS1<{ps1_repl} bar "
                    f"& FS1<{fs1_repl} L/min) is not met ({len(degraded_cycles)}/{req_cycles} cycles). WAIT does not authorize continued operation."
                )
                what_would_change = f"{req_cycles} consecutive causal cycles showing PS1 < {ps1_repl} bar AND FS1 < {fs1_repl} L/min."
                does_not_authorize = True
        elif req.proposed_action == ProposedActionType.INSPECT_COMPRESSOR:
            tp2 = usable_channels["TP2"].value or 0.0
            oil_temp = usable_channels["Oil_temperature"].value or 0.0
            dv_p = usable_channels["DV_pressure"].value if "DV_pressure" in usable_channels and usable_channels["DV_pressure"].value is not None else 0.0
            if effective_context in ("UNLOADED", "OFFLINE", "STARTUP"):
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"Compressor operating context is {effective_context}. "
                    f"Transient/idling TP2 ({tp2:.2f} bar) is expected behavior, not a steady-state air leak."
                )
                what_would_change = f"Compressor enters LOADED state (COMP=0) with TP2 < {tp2_min} bar, Oil_temperature > {oil_max} degC, or DV_pressure > {dv_max} bar."
                does_not_authorize = True
            elif tp2 < tp2_min or oil_temp > oil_max or dv_p > dv_max or effective_wait_restrictions or ctx.operational_signals:
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Fresh LOADED compressor deviation (TP2={tp2:.2f} bar, Oil_temperature={oil_temp:.1f} degC, "
                    f"DV_pressure={dv_p:.2f} bar) satisfies {std.standard_id} for Inspect Compressor."
                )
                what_would_change = "Deviation clearing inside LOADED reference band or window expiry."
                does_not_authorize = False
                expires_at = latest.available_time + timedelta(seconds=ttl_seconds)
            else:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"LOADED channels inside nominal band (TP2={tp2:.2f} bar, Oil_temperature={oil_temp:.1f} degC). "
                    "Inspection condition is not triggered."
                )
                what_would_change = f"LOADED observation with TP2 < {tp2_min} bar, Oil_temperature > {oil_max} degC, or DV_pressure > {dv_max} bar."
                does_not_authorize = True
        elif req.proposed_action == ProposedActionType.POST_REPAIR_RESTART:
            tp2 = usable_channels["TP2"].value or 0.0
            oil_temp = usable_channels["Oil_temperature"].value or 0.0
            if effective_wait_restrictions:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"Active restriction ({'; '.join(effective_wait_restrictions)}) blocks Return to Service "
                    "even after BL-v2 verification. WAIT does NOT authorize restart."
                )
                what_would_change = "Clear operational/safety restriction (e.g. Oil_level=1, maintenance hold cleared) before re-evaluating."
                does_not_authorize = True
            elif effective_context == "LOADED" and tp2 >= tp2_min and oil_temp <= oil_max:
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Baseline v2 validated ({baseline_checked.clean_active_windows}/{baseline_checked.required_active_windows} "
                    f"clean windows, intervention={baseline_checked.intervention_reference or 'documented'}, sign-off={baseline_checked.signoff_actor}), "
                    f"Oil_level=1, and nominal LOADED telemetry satisfy {std.standard_id} for Return to Service (illustrative TTL {ttl_seconds}s)."
                )
                what_would_change = f"TTL expiry (> {ttl_seconds}s without fresh data), Oil_level=0, maintenance hold, or pressure/temp deviation."
                does_not_authorize = False
                expires_at = latest.available_time + timedelta(seconds=ttl_seconds)
            else:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"BL-v2 is verified, but current window ({effective_context}, TP2={tp2:.2f} bar, "
                    f"Oil_temperature={oil_temp:.1f} degC) is not a healthy LOADED confirmation."
                )
                what_would_change = f"Fresh LOADED window with TP2 >= {tp2_min} bar and Oil_temperature <= {oil_max} degC."
                does_not_authorize = True
        elif req.proposed_action == ProposedActionType.ISOLATE_OR_REPAIR:
            tp2 = usable_channels["TP2"].value or 0.0
            oil_temp = usable_channels["Oil_temperature"].value or 0.0
            dv_p = usable_channels["DV_pressure"].value or 0.0
            if (effective_context == "LOADED" and (tp2 < tp2_crit or oil_temp > oil_max or dv_p > dv_max)) or effective_wait_restrictions:
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Independent inspection corroborates severe LOADED fault or restriction "
                    f"(TP2={tp2:.2f} bar, Oil_temperature={oil_temp:.1f} degC, restrictions={effective_wait_restrictions}). "
                    f"Authorized to Perform Repair under {std.standard_id}."
                )
                what_would_change = "Post-repair re-baselining completion."
                does_not_authorize = False
            else:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    "Independent inspection present, but sustained critical compressor repair thresholds "
                    f"(LOADED TP2 < {tp2_crit} bar, Oil_temperature > {oil_max} degC, or active restriction) are not met."
                )
                what_would_change = "Escalating LOADED fault corroborated across channels and inspection."
                does_not_authorize = True
        elif profile_id == "uci_hydraulic_test_bench":
            ps1_val = usable_channels["PS1"].value
            fs1_val = usable_channels["FS1"].value
            active_alert = (ps1_val is not None and ps1_val < ps1_insp) or (fs1_val is not None and fs1_val < fs1_insp)
            if active_alert:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"Active hydraulic deviation (PS1={ps1_val} bar, FS1={fs1_val} L/min) prevents authorizing "
                    "continued operation under STD-CONT-v1. WAIT does NOT authorize continued operation."
                )
                what_would_change = "Verified repair + post-repair baseline validation + nominal readings."
                does_not_authorize = True
            else:
                verdict = AuthorityVerdict.ACT
                rationale = "Verified baseline and fresh nominal channels satisfy STD-CONT-v1."
                what_would_change = "Any Level 2 deviation, baseline review trigger, or expired channel."
                does_not_authorize = False
                expires_at = latest.available_time + timedelta(seconds=ttl_seconds)
        else:  # MetroPT-3 CONTINUE_OPERATION
            tp2 = usable_channels["TP2"].value or 0.0
            oil_temp = usable_channels["Oil_temperature"].value or 0.0
            dv_p = usable_channels["DV_pressure"].value if "DV_pressure" in usable_channels and usable_channels["DV_pressure"].value is not None else 0.0
            if effective_wait_restrictions:
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"Active compressor restriction ({'; '.join(effective_wait_restrictions)}) prohibits continued operation "
                    f"under {std.standard_id}. WAIT does NOT authorize continued operation."
                )
                what_would_change = "Restore Oil_level=1, clear any restriction/hold, and ingest fresh qualified LOADED window."
                does_not_authorize = True
            elif effective_context == "LOADED" and (tp2 < tp2_min or oil_temp > oil_max or dv_p > dv_max):
                verdict = AuthorityVerdict.WAIT
                rationale = (
                    f"Active LOADED anomaly (TP2={tp2:.2f} bar, Oil_temperature={oil_temp:.1f} degC, DV_pressure={dv_p:.2f} bar) "
                    f"blocks continued operation under {std.standard_id}."
                )
                what_would_change = "Maintenance inspection, repair, and BL-v2 maturation."
                does_not_authorize = True
            else:
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Verified baseline, fresh {effective_context} compressor channels, Oil_level=1, and no active hold satisfy "
                    f"{std.standard_id} (illustrative Continue Operation TTL {ttl_seconds}s)."
                )
                what_would_change = f"TTL expiry (> {ttl_seconds}s without fresh data), active maintenance hold, Oil_level=0, or LOADED deviation."
                does_not_authorize = False
                expires_at = latest.available_time + timedelta(seconds=ttl_seconds)

        return self._build_record(
            rec_id=rec_id,
            req=req,
            std=std,
            profile_id=profile_id,
            operating_context=effective_context,
            documented_time=latest.documented_time,
            expires_at=expires_at,
            verdict=verdict,
            rationale=rationale,
            available=evidence_available,
            missing=missing_evidence,
            what_would_change=what_would_change,
            does_not_authorize=does_not_authorize,
            independent_sources=len(provenance_groups),
            fault_channels=fault_channels,
            prev_hash=prev_hash,
            block_index=block_index,
            evaluated_at=now,
        )

    def _build_record(
        self,
        rec_id: str,
        req: ActionEvaluationRequest,
        std: ActionStandardRule,
        verdict: AuthorityVerdict,
        rationale: str,
        available: List[str],
        missing: List[str],
        what_would_change: str,
        does_not_authorize: bool,
        independent_sources: int,
        fault_channels: List[str],
        prev_hash: str,
        block_index: int,
        evaluated_at: datetime,
        profile_id: str = "metropt3_air_compressor",
        operating_context: Optional[str] = None,
        documented_time: Optional[datetime] = None,
        expires_at: Optional[datetime] = None,
        supersedes_decision_id: Optional[str] = None,
    ) -> DecisionRecord8Field:
        rec = DecisionRecord8Field(
            record_id=rec_id,
            tenant_id=req.tenant_id,
            asset_id=req.asset_id,
            cutoff_cycle=req.cutoff_cycle,
            evaluated_at=evaluated_at,
            proposed_action=req.proposed_action.value,
            evidence_available=available,
            missing_evidence=missing,
            required_standard=f"{std.standard_id} v{std.version} ({std.rule_source})",
            verdict=verdict,
            rationale=rationale,
            decision_owner={
                "lotew_evaluator": "Lotew Core Authority Engine v2.1",
                "operational_owner": "Metro Fleet Supervisor (Pending operational decision)"
                if profile_id == "metropt3_air_compressor"
                else "Demo Site Supervisor (Pending operational decision)",
            },
            later_outcome="UNKNOWN",
            what_would_change_this=what_would_change,
            does_not_authorize_operation=does_not_authorize,
            independent_sources_count=independent_sources,
            excluded_fault_channels=fault_channels,
            profile_id=profile_id,
            operating_context=operating_context,
            documented_time=documented_time,
            expires_at=expires_at,
            supersedes_decision_id=supersedes_decision_id,
            provisional_status=std.provisional_status,
            canonical_data_sha256="",
            previous_hash=prev_hash,
            block_hash="",
            block_index=block_index,
        )
        c_sha, b_hash = compute_decision_hashes(extract_canonical_hash_payload(rec), prev_hash)
        rec.canonical_data_sha256 = c_sha
        rec.block_hash = b_hash
        return rec

    def verify_chain(self, req: ChainVerificationRequest) -> ChainVerificationResponse:
        """A09: Validates 64-char SHA-256 content hashes, chain links, and optional trusted head."""
        if not req.records:
            return ChainVerificationResponse(
                verified=False,
                head_match=False,
                reason="Empty chain provided.",
                entries=[],
            )

        entries: List[ChainVerificationEntry] = []
        all_ok = True
        expected_prev = self.genesis_hash

        for idx, rec in enumerate(req.records):
            recomputed_sha, recomputed_block = compute_decision_hashes(
                extract_canonical_hash_payload(rec),
                expected_prev if idx > 0 else rec.previous_hash,
            )
            content_ok = recomputed_sha == rec.canonical_data_sha256 and len(rec.canonical_data_sha256) == 64
            link_ok = (rec.previous_hash == expected_prev) if idx > 0 else True
            block_ok = recomputed_block == rec.block_hash and len(rec.block_hash) == 64

            if not (content_ok and link_ok and block_ok):
                all_ok = False

            entries.append(
                ChainVerificationEntry(
                    record_id=rec.record_id,
                    block_index=rec.block_index,
                    content_hash_match=content_ok,
                    chain_link_match=link_ok and block_ok,
                    status="OK" if (content_ok and link_ok and block_ok) else "TAMPER_OR_LINK_MISMATCH",
                )
            )
            expected_prev = rec.block_hash

        head_ok = True
        if req.trusted_head_hash is not None:
            head_ok = req.records[-1].block_hash == req.trusted_head_hash
            if not head_ok:
                all_ok = False

        reason = "All records and chain links verified intact." if all_ok else (
            "Trusted head mismatch (missing/removed trailing entry)." if not head_ok
            else "Content hash or chain link mismatch detected."
        )
        return ChainVerificationResponse(
            verified=all_ok,
            head_match=head_ok,
            reason=reason,
            entries=entries,
        )

