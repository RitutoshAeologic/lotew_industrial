"""
Lotew Core Action-Specific Authority Engine.
Evaluates whether causal evidence available at cutoff_time justifies a specific proposed action
against a frozen, versioned ActionStandard (ACT / WAIT / GET_MORE_EVIDENCE / ENGINE_ERROR).
"""

from datetime import datetime, timezone
import hashlib
import json
from typing import Dict, List, Optional, Tuple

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

FROZEN_ACTION_STANDARDS: Dict[ProposedActionType, ActionStandardRule] = {
    ProposedActionType.INSPECT_PUMP: ActionStandardRule(
        action=ProposedActionType.INSPECT_PUMP,
        standard_id="STD-INSP-v1",
        version="1.0.0",
        required_channels=["PS1", "FS1"],
        freshness_max_cycles=10,
        freshness_ttl_seconds=3600,
        requires_independent_inspection=False,
        requires_verified_baseline=False,
        blocks_act_on_active_alert=False,
        rule_source="ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3)",
    ),
    ProposedActionType.REPLACE_PUMP: ActionStandardRule(
        action=ProposedActionType.REPLACE_PUMP,
        standard_id="STD-REPL-v1",
        version="1.0.0",
        required_channels=["PS1", "FS1"],
        freshness_max_cycles=10,
        freshness_ttl_seconds=3600,
        requires_independent_inspection=True,
        requires_verified_baseline=False,
        blocks_act_on_active_alert=False,
        rule_source="ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3)",
    ),
    ProposedActionType.CONTINUE_OPERATION: ActionStandardRule(
        action=ProposedActionType.CONTINUE_OPERATION,
        standard_id="STD-CONT-v1",
        version="1.0.0",
        required_channels=["PS1", "FS1", "TS1"],
        freshness_max_cycles=10,
        freshness_ttl_seconds=3600,
        requires_independent_inspection=False,
        requires_verified_baseline=True,
        blocks_act_on_active_alert=True,
        rule_source="ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3)",
    ),
}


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
    if repair_occurred:
        updated.validity_status = BaselineValidityStatus.REVIEW_REQUIRED
        updated.independently_verified = False
        updated.drift_status = "UNKNOWN_POST_REPAIR"
    elif not updated.independently_verified:
        updated.validity_status = BaselineValidityStatus.UNVERIFIED_STABILITY
        if updated.drift_status in ("0", "0.0", "ZERO"):
            updated.drift_status = "UNKNOWN"
    else:
        updated.validity_status = BaselineValidityStatus.VERIFIED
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
        std = FROZEN_ACTION_STANDARDS[req.proposed_action]
        rec_id = record_id or f"DR-{req.asset_id}-{req.proposed_action.value[:4]}-{req.cutoff_cycle}"

        # A10: Technical failure must never be interpreted as ACT
        if req.simulate_engine_failure:
            verdict = AuthorityVerdict.ENGINE_ERROR
            rationale = "Evaluation engine technical failure. No authority verdict established; not ACT."
            missing = ["ENGINE_AVAILABILITY"]
            available = []
            what_would_change = "Restore evaluation engine service and re-run causal evaluation."
            return self._build_record(
                rec_id=rec_id,
                req=req,
                std=std,
                verdict=verdict,
                rationale=rationale,
                available=available,
                missing=missing,
                what_would_change=what_would_change,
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
        is_expired = age_seconds > std.freshness_ttl_seconds or cycle_gap > std.freshness_max_cycles

        # A02 & A04: Exclude fault channels while preserving usable channels
        usable_channels = {}
        fault_channels = []
        provenance_groups = set()
        for ch in latest.channels:
            if ch.is_fault or ch.value is None:
                fault_channels.append(f"{ch.channel}({ch.fault_code or 'FAULT'})")
            else:
                usable_channels[ch.channel] = ch
                provenance_groups.add(ch.provenance_group)

        if latest.independent_inspection_present and latest.inspection_provenance_group:
            provenance_groups.add(latest.inspection_provenance_group)

        evidence_available = [
            f"{k}={v.value} {v.unit} [group={v.provenance_group}, {v.corroboration_status}]"
            for k, v in usable_channels.items()
        ]
        if latest.independent_inspection_present:
            evidence_available.append(
                f"Independent physical inspection [group={latest.inspection_provenance_group}]"
            )
        if req.state_confidence is not None:
            evidence_available.append(f"Descriptive state_confidence={req.state_confidence:.2f} (non-authoritative)")

        missing_evidence: List[str] = []
        if is_expired:
            missing_evidence.append(
                f"FRESH_OBSERVATION (latest cycle={latest.cycle_id}, age={int(age_seconds)}s exceeds TTL {std.freshness_ttl_seconds}s)"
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
            missing_evidence.append(f"VERIFIED_BASELINE (current={baseline_checked.validity_status.value})")

        # Determine verdict (A06: state_confidence cannot compensate for missing mandatory evidence)
        if missing_evidence:
            verdict = AuthorityVerdict.GET_MORE_EVIDENCE
            rationale = (
                f"Cannot establish {req.proposed_action.value} under {std.standard_id} v{std.version}: "
                f"missing {', '.join(missing_evidence)}."
            )
            what_would_change = f"Provide {', '.join(missing_evidence)}."
            does_not_authorize = True
        elif req.proposed_action == ProposedActionType.INSPECT_PUMP:
            ps1_val = usable_channels["PS1"].value
            fs1_val = usable_channels["FS1"].value
            if (ps1_val is not None and ps1_val < 150.0) or (fs1_val is not None and fs1_val < 18.5):
                verdict = AuthorityVerdict.ACT
                rationale = (
                    f"Fresh qualified readings (PS1={ps1_val} bar, FS1={fs1_val} L/min) satisfy "
                    f"{std.standard_id} for technical inspection. Corroboration from {len(provenance_groups)} "
                    "provenance group(s) is support, not proof."
                )
                what_would_change = "Readings returning within nominal band or channel fault invalidation."
                does_not_authorize = False
            else:
                verdict = AuthorityVerdict.WAIT
                rationale = "Observed pressure and flow remain within reference range; inspection not currently indicated."
                what_would_change = "PS1 < 150.0 bar or FS1 < 18.5 L/min on a qualified cycle."
                does_not_authorize = True
        elif req.proposed_action == ProposedActionType.REPLACE_PUMP:
            # Check sustained degradation across >= 4 recent causal cycles
            degraded_cycles = [
                o for o in causal_obs[-4:]
                if any(c.channel == "PS1" and not c.is_fault and (c.value or 999) < 146.0 for c in o.channels)
                and any(c.channel == "FS1" and not c.is_fault and (c.value or 999) < 18.0 for c in o.channels)
            ]
            if len(degraded_cycles) >= 4:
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
                    f"Independent inspection present, but sustained replacement threshold (4 cycles PS1<146 bar "
                    f"& FS1<18.0 L/min) is not met ({len(degraded_cycles)}/4 cycles). WAIT does not authorize continued operation."
                )
                what_would_change = "4 consecutive causal cycles showing PS1 < 146.0 bar AND FS1 < 18.0 L/min."
                does_not_authorize = True
        else:  # CONTINUE_OPERATION
            ps1_val = usable_channels["PS1"].value
            fs1_val = usable_channels["FS1"].value
            active_alert = (ps1_val is not None and ps1_val < 150.0) or (fs1_val is not None and fs1_val < 18.5)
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

        return self._build_record(
            rec_id=rec_id,
            req=req,
            std=std,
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
                "lotew_evaluator": "Lotew Core Authority Engine v2.0",
                "operational_owner": "Demo Site Supervisor (Pending operational decision)",
            },
            later_outcome="UNKNOWN",
            what_would_change_this=what_would_change,
            does_not_authorize_operation=does_not_authorize,
            independent_sources_count=independent_sources,
            excluded_fault_channels=fault_channels,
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

