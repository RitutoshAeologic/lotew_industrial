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


def test_lps_1_and_oil_level_0_block_continue_with_wait():
    """LPS == 1 or Oil_level == 0 (Verified UCI polarities) must yield WAIT restriction."""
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
    for kw in ({"lps": 1.0, "oil_level": 1.0}, {"lps": 0.0, "oil_level": 0.0}):
        obs = CausalObservationInput(
            tenant_id="metro_porto",
            asset_id="APU-01",
            profile_id="metropt3_air_compressor",
            cycle_id=2,
            event_time=t0,
            ingestion_time=t0,
            available_time=t0,
            channels=_metro_channels(**kw),
        )
        res = engine.evaluate(
            ActionEvaluationRequest(
                tenant_id="metro_porto",
                asset_id="APU-01",
                proposed_action=ProposedActionType.CONTINUE_OPERATION,
                cutoff_time=t0 + timedelta(seconds=10),
                cutoff_cycle=2,
                observations=[obs],
                baseline=baseline,
            )
        )
        assert res.verdict == AuthorityVerdict.WAIT
        assert res.does_not_authorize_operation is True
