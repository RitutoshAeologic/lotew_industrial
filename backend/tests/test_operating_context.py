"""
Tests for Operating Context Classifier & Cross-Channel Safety Rules.
"""

from datetime import datetime, timedelta, timezone
from app.models.authority import (
    ActionEvaluationRequest,
    AuthorityVerdict,
    BaselineRecord,
    BaselineValidityStatus,
    CausalObservationInput,
    ChannelReading,
    ProposedActionType,
)
from app.services.authority_engine import AuthorityEngine
from app.services.operating_context import classify_operating_context


def _metro_channels(
    tp2: float = 9.0,
    tp3: float = 9.0,
    dv: float = -0.02,
    oil_temp: float = 58.0,
    current: float = 6.1,
    comp: float = 0.0,
    lps: float = 0.0,
    oil_level: float = 1.0,
):
    return [
        ChannelReading(channel="TP2", value=tp2, unit="bar", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="TP3", value=tp3, unit="bar", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="DV_pressure", value=dv, unit="bar", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="Oil_temperature", value=oil_temp, unit="degC", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="Motor_current", value=current, unit="A", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="COMP", value=comp, unit="bool", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="LPS", value=lps, unit="bool", provenance_group="APU_PLC_GATEWAY"),
        ChannelReading(channel="Oil_level", value=oil_level, unit="bool", provenance_group="APU_PLC_GATEWAY"),
    ]


def test_unloaded_low_tp2_does_not_trigger_leak_inspection():
    """COMP=1 idling with TP2=-0.01 bar -> UNLOADED -> INSPECT_COMPRESSOR must return WAIT, not ACT."""
    ctx = classify_operating_context(
        {"TP2": -0.01, "TP3": 8.4, "Oil_temperature": 55.0, "Motor_current": 4.3, "COMP": 1.0, "LPS": 0.0, "Oil_level": 1.0}
    )
    assert ctx.operating_context == "UNLOADED"
    assert ctx.is_active_loaded is False

    engine = AuthorityEngine()
    t0 = datetime(2020, 2, 1, 8, 0, 0, tzinfo=timezone.utc)
    obs = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-01",
        profile_id="metropt3_air_compressor",
        cycle_id=1,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(tp2=-0.01, current=4.3, comp=1.0),
    )
    res = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-01",
            proposed_action=ProposedActionType.INSPECT_COMPRESSOR,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=1,
            observations=[obs],
            baseline=BaselineRecord(
                baseline_id="BL-APU01-v1",
                asset_id="APU-01",
                tenant_id="metro_porto",
                baseline_origin="Feb 2020 Commissioning",
                operating_regime="LOADED/UNLOADED",
                validity_status=BaselineValidityStatus.VERIFIED,
                independently_verified=True,
            ),
        )
    )
    assert res.verdict == AuthorityVerdict.WAIT
    assert res.operating_context == "UNLOADED"


def test_offline_and_sensor_gap_classification():
    offline = classify_operating_context(
        {"TP2": 0.0, "TP3": 0.0, "Oil_temperature": 24.0, "Motor_current": 0.0, "COMP": 1.0}
    )
    assert offline.operating_context == "OFFLINE"

    gap = classify_operating_context(
        {"TP2": 8.9, "TP3": 8.8, "Oil_temperature": 55.0, "Motor_current": 6.0, "COMP": 0.0},
        gap_seconds=120.0,
        gap_threshold_seconds=60.0,
    )
    assert gap.operating_context == "SENSOR_GAP"


def test_lps_operational_evidence_vs_oil_level_and_maintenance_hold_wait():
    """
    Client rules (#3):
    - LPS == 1 is relevant operational evidence (does NOT auto-force WAIT unless configured in ActionStandard).
    - Oil_level == 0 triggers WAIT restriction.
    - A documented active maintenance hold independently produces WAIT even when telemetry has expired,
      and carries [SIMULATED] when maintenance_hold_is_simulated=True.
    """
    engine = AuthorityEngine()
    t0 = datetime(2020, 6, 6, 19, 42, 0, tzinfo=timezone.utc)
    baseline = BaselineRecord(
        baseline_id="BL-APU01-v1",
        asset_id="APU-01",
        tenant_id="metro_porto",
        baseline_origin="Feb 2020",
        operating_regime="LOADED",
        validity_status=BaselineValidityStatus.VERIFIED,
        independently_verified=True,
    )
    # 1. LPS == 1 inside otherwise nominal LOADED window -> ACT, with LPS=1 logged in evidence_available
    obs_lps = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-01",
        profile_id="metropt3_air_compressor",
        cycle_id=2,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(lps=1.0, oil_level=1.0),
    )
    res_lps = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-01",
            proposed_action=ProposedActionType.CONTINUE_OPERATION,
            cutoff_time=t0 + timedelta(seconds=10),
            cutoff_cycle=2,
            observations=[obs_lps],
            baseline=baseline,
        )
    )
    assert res_lps.verdict == AuthorityVerdict.ACT
    assert any("LPS=1" in item for item in res_lps.evidence_available)

    # 2. Oil_level == 0 -> WAIT
    obs_oil = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-01",
        profile_id="metropt3_air_compressor",
        cycle_id=2,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(lps=0.0, oil_level=0.0),
    )
    res_oil = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-01",
            proposed_action=ProposedActionType.CONTINUE_OPERATION,
            cutoff_time=t0 + timedelta(seconds=10),
            cutoff_cycle=2,
            observations=[obs_oil],
            baseline=baseline,
        )
    )
    assert res_oil.verdict == AuthorityVerdict.WAIT
    assert res_oil.does_not_authorize_operation is True

    # 3. Documented active maintenance hold [SIMULATED] independently yields WAIT even after 900s expiry
    obs_fresh = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-01",
        profile_id="metropt3_air_compressor",
        cycle_id=2,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(lps=0.0, oil_level=1.0),
    )
    res_hold = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-01",
            proposed_action=ProposedActionType.CONTINUE_OPERATION,
            cutoff_time=t0 + timedelta(minutes=25),  # > 900s TTL
            cutoff_cycle=4,
            observations=[obs_fresh],
            baseline=baseline,
            active_maintenance_hold=True,
            maintenance_hold_reason="Workshop valve inspection hold",
            maintenance_hold_is_simulated=True,
        )
    )
    assert res_hold.verdict == AuthorityVerdict.WAIT
    assert res_hold.does_not_authorize_operation is True
    assert "[SIMULATED]" in res_hold.rationale


def test_startup_conflicting_and_inspect_without_baseline():
    """Verify Batch 2 STARTUP, CONFLICTING, provenance, cross-context mismatch, and STD-COMP-INSP-v1 rules."""
    startup = classify_operating_context(
        {"TP2": 4.2, "TP3": 8.2, "Oil_temperature": 52.0, "Motor_current": 8.9, "COMP": 0.0, "LPS": 0.0, "Oil_level": 1.0}
    )
    assert startup.operating_context == "STARTUP"
    assert startup.provenance == "INFERRED"
    assert startup.is_active_loaded is False

    conflicting = classify_operating_context(
        {"TP2": 9.1, "TP3": 9.0, "Oil_temperature": 55.0, "Motor_current": 0.05, "COMP": 0.0, "LPS": 0.0, "Oil_level": 1.0}
    )
    assert conflicting.operating_context == "CONFLICTING"

    supplied = classify_operating_context(
        {"TP2": 9.0, "TP3": 9.0, "Oil_temperature": 55.0, "Motor_current": 6.1, "COMP": 0.0},
        supplied_context="LOADED",
    )
    assert supplied.operating_context == "LOADED"
    assert supplied.provenance == "DIRECTLY_SUPPLIED"

    engine = AuthorityEngine()
    t0 = datetime(2020, 4, 18, 12, 0, 0, tzinfo=timezone.utc)
    # 1) CONFLICTING context must fail safe to GET_MORE_EVIDENCE
    obs_conflict = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-TRN-01",
        profile_id="metropt3_air_compressor",
        cycle_id=10,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(tp2=9.1, tp3=9.0, current=0.05, comp=0.0),
    )
    res_conflict = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-TRN-01",
            proposed_action=ProposedActionType.CONTINUE_OPERATION,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=10,
            observations=[obs_conflict],
        )
    )
    assert res_conflict.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert res_conflict.operating_context == "CONFLICTING"

    # 2) INSPECT_COMPRESSOR can ACT on qualified LOADED pressure leak even WITHOUT verified baseline
    obs_leak = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-TRN-01",
        profile_id="metropt3_air_compressor",
        operating_context="LOADED",
        cycle_id=11,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(tp2=6.8, tp3=7.9, dv=1.8, oil_temp=68.0, current=6.5, comp=0.0),
    )
    res_insp = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-TRN-01",
            proposed_action=ProposedActionType.INSPECT_COMPRESSOR,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=11,
            observations=[obs_leak],
            baseline=None,
        )
    )
    assert res_insp.verdict == AuthorityVerdict.ACT

    # 3) Cross-context mismatch: STARTUP observation evaluated against LOADED_ONLY baseline -> GET_MORE_EVIDENCE
    obs_startup = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-TRN-01",
        profile_id="metropt3_air_compressor",
        operating_context="STARTUP",
        cycle_id=12,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=_metro_channels(tp2=5.0, tp3=8.2, current=9.0, comp=0.0),
    )
    bl_loaded_only = BaselineRecord(
        baseline_id="BL-APU01-LOADED",
        asset_id="APU-TRN-01",
        tenant_id="metro_porto",
        baseline_origin="Commissioning",
        operating_regime="LOADED_ONLY",
        validity_status=BaselineValidityStatus.VERIFIED,
        independently_verified=True,
    )
    res_mismatch = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-TRN-01",
            proposed_action=ProposedActionType.CONTINUE_OPERATION,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=12,
            observations=[obs_startup],
            baseline=bl_loaded_only,
        )
    )
    assert res_mismatch.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert any("MATCHING_OPERATING_CONTEXT" in m for m in res_mismatch.missing_evidence)
