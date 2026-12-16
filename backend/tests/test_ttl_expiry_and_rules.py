"""
Tests for Append-Only 900s (15-min) Automatic TTL Expiry & Two-Stage BL-v2 Maturation.
"""

from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from app.models.authority import (
    ActionEvaluationRequest,
    AuthorityVerdict,
    BaselineRecord,
    CausalObservationInput,
    ChannelReading,
    ProposedActionType,
)
from app.services.industrial_pipeline import IndustrialPipelineService
from app.services.ttl_sweeper import sweep_expired_decisions_once


def test_append_only_ttl_sweeper_never_mutates_sealed_row():
    """Guardrail #1: Expiry must append a new GET_MORE_EVIDENCE row referencing supersedes_decision_id."""
    pipeline = IndustrialPipelineService()
    t0 = datetime(2020, 6, 8, 12, 0, 0, tzinfo=timezone.utc)
    obs = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-TTL-TEST",
        profile_id="metropt3_air_compressor",
        operating_context="LOADED",
        cycle_id=10,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=[
            ChannelReading(channel="TP2", value=9.0, unit="bar"),
            ChannelReading(channel="TP3", value=9.0, unit="bar"),
            ChannelReading(channel="DV_pressure", value=0.0, unit="bar"),
            ChannelReading(channel="Oil_temperature", value=58.0, unit="degC"),
            ChannelReading(channel="Motor_current", value=6.1, unit="A"),
            ChannelReading(channel="COMP", value=0.0, unit="bool"),
            ChannelReading(channel="LPS", value=0.0, unit="bool"),
            ChannelReading(channel="Oil_level", value=1.0, unit="bool"),
        ],
    )
    bl = BaselineRecord(
        baseline_id="BL-TTL-v1",
        asset_id="APU-TTL-TEST",
        tenant_id="metro_porto",
        baseline_origin="Handover",
        operating_regime="LOADED",
        independently_verified=True,
    )
    act_rec = pipeline.evaluate_and_seal(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-TTL-TEST",
            profile_id="metropt3_air_compressor",
            proposed_action=ProposedActionType.CONTINUE_OPERATION,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=10,
            observations=[obs],
            baseline=bl,
        )
    )
    assert act_rec.verdict == AuthorityVerdict.ACT
    assert act_rec.expires_at == t0 + timedelta(seconds=900)
    orig_sha = act_rec.canonical_data_sha256

    # Before 900s: sweep produces nothing for APU-TTL-TEST
    early = [r for r in sweep_expired_decisions_once(pipeline, now=t0 + timedelta(seconds=300)) if r.asset_id == "APU-TTL-TEST"]
    assert len(early) == 0

    # After 900s: appends GET_MORE_EVIDENCE superseding row, original ACT stays unchanged!
    appended = [r for r in sweep_expired_decisions_once(pipeline, now=t0 + timedelta(seconds=905)) if r.asset_id == "APU-TTL-TEST"]
    assert len(appended) == 1
    exp_rec = appended[0]
    assert exp_rec.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert exp_rec.supersedes_decision_id == act_rec.record_id
    assert pipeline.sealed_records[act_rec.record_id].verdict == AuthorityVerdict.ACT
    assert pipeline.sealed_records[act_rec.record_id].canonical_data_sha256 == orig_sha

    # Second sweep is strictly idempotent
    second = [r for r in sweep_expired_decisions_once(pipeline, now=t0 + timedelta(seconds=1000)) if r.asset_id == "APU-TTL-TEST"]
    assert len(second) == 0


def test_two_stage_bl_v2_maturation_and_signoff_api(client: TestClient):
    """Two-Stage BL-v2: 3/6 windows or unsigned blocks POST_REPAIR_RESTART; signoff promotes to ACT."""
    pipeline = IndustrialPipelineService()
    t0 = datetime(2020, 6, 8, 12, 30, 0, tzinfo=timezone.utc)
    obs = CausalObservationInput(
        tenant_id="metro_porto",
        asset_id="APU-TRN-01",
        profile_id="metropt3_air_compressor",
        operating_context="LOADED",
        cycle_id=12,
        event_time=t0,
        ingestion_time=t0,
        available_time=t0,
        channels=[
            ChannelReading(channel="TP2", value=8.6, unit="bar", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="TP3", value=8.8, unit="bar", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="DV_pressure", value=0.0, unit="bar", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="Oil_temperature", value=59.0, unit="degC", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="Motor_current", value=6.0, unit="A", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="COMP", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="LPS", value=0.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
            ChannelReading(channel="Oil_level", value=1.0, unit="bool", provenance_group="APU_PLC_GATEWAY"),
        ],
        independent_inspection_present=True,
        inspection_provenance_group="INDEPENDENT_QA_SIGN_OFF",
    )

    # Stage 1 incomplete (3/6)
    bl_stage1 = pipeline.baselines["BL-APU01-v2"].model_copy(update={"clean_active_windows": 3, "independently_verified": False})
    r1 = pipeline.authority_engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-TRN-01",
            proposed_action=ProposedActionType.POST_REPAIR_RESTART,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=12,
            observations=[obs],
            baseline=bl_stage1,
        )
    )
    assert r1.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert any("STAGE_1" in m for m in r1.missing_evidence)

    # Stage 1 complete (6/6), Stage 2 unsigned -> still GET_MORE_EVIDENCE
    bl_unsigned = bl_stage1.model_copy(update={"clean_active_windows": 6, "independently_verified": False})
    r2 = pipeline.authority_engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="metro_porto",
            asset_id="APU-TRN-01",
            proposed_action=ProposedActionType.POST_REPAIR_RESTART,
            cutoff_time=t0 + timedelta(seconds=5),
            cutoff_cycle=12,
            observations=[obs],
            baseline=bl_unsigned,
        )
    )
    assert r2.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert any("STAGE_2" in m for m in r2.missing_evidence)

    # Signoff API at 3/6 Stage-1 windows MUST NOT fabricate 6/6 or promote to VERIFIED
    from app.services.industrial_pipeline import get_shared_pipeline_service
    shared_pipe = get_shared_pipeline_service()
    shared_pipe.baselines["BL-APU01-v2"] = shared_pipe.baselines["BL-APU01-v2"].model_copy(
        update={"clean_active_windows": 3, "independently_verified": False}
    )

    resp_early = client.post("/api/v1/industrial/assets/APU-TRN-01/baseline/verify-signoff", json={
        "asset_id": "APU-TRN-01",
        "baseline_id": "BL-APU01-v2",
        "verifier_id": "chief.engineer@metro-porto.example.test",
    })
    assert resp_early.status_code == 200
    body_early = resp_early.json()
    assert body_early["validity_status"] == "UNVERIFIED_STABILITY"
    assert body_early["clean_active_windows"] == 3
    assert body_early["independently_verified"] is True

    # Observe 3 genuine clean LOADED windows via process_canonical_observation -> reaches 6/6 -> auto-promotes to VERIFIED
    from app.models.canonical import CanonicalObservation, TimestampsBlock
    for w_idx in (1001, 1002, 1003):
        ts = datetime(2020, 6, 8, 22, 40 + (w_idx - 1000) * 5, 0, tzinfo=timezone.utc)
        canon = CanonicalObservation(
            tenant_id="metro_porto",
            profile_id="metropt3_air_compressor",
            operating_context="LOADED",
            source={"adapter": "test_maturation", "source_file": "synthetic_clean_loaded"},
            timestamps=TimestampsBlock(event_time=ts, ingestion_time=ts, available_time=ts),
            asset={"asset_id": "APU-TRN-01", "asset_type": "AirCompressor_APU"},
            measurements={
                "components": {
                    "compressor_motor": {"TP2": {"latest": 9.1, "unit": "bar"}, "Motor_current": {"latest": 6.1, "unit": "A"}, "COMP": {"latest": 0.0, "unit": "bool"}},
                    "pneumatic_reservoir": {"TP3": {"latest": 9.1, "unit": "bar"}, "LPS": {"latest": 0.0, "unit": "bool"}},
                    "oil_circuit": {"Oil_temperature": {"latest": 58.0, "unit": "degC"}, "Oil_level": {"latest": 1.0, "unit": "bool"}},
                },
                "operating_context": {"operating_context": "LOADED", "provenance": "DIRECTLY_SUPPLIED", "is_healthy_for_maturation": True},
            },
            metadata={"sha256_raw": "0" * 64, "row_count_raw": 30},
        )
        shared_pipe.process_canonical_observation(canon, cycle_id=w_idx)

    resp = client.post("/api/v1/industrial/assets/APU-TRN-01/baseline/verify-signoff", json={
        "asset_id": "APU-TRN-01",
        "baseline_id": "BL-APU01-v2",
        "verifier_id": "chief.engineer@metro-porto.example.test",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["validity_status"] == "VERIFIED"
    assert body["maturation_stage"] == "STAGE_2_VERIFIED"
    assert body["clean_active_windows"] >= 6


def test_baseline_v2_persistence_schema_and_rejection_state():
    pipe = IndustrialPipelineService()
    written_rows = []
    pipe._sb_write = lambda table, payload, upsert=False: written_rows.append((table, payload, upsert))

    # Pending review when intervention/inspection requirements are not satisfied despite 6 windows + signoff
    if "BL-APU01-v2" in pipe.baselines:
        pipe.baselines["BL-APU01-v2"].clean_active_windows = 6
    incomplete = pipe.verify_baseline_v2_signoff(
        asset_id="APU-TRN-01",
        baseline_id="BL-APU01-v2",
        verifier_id="admin@lotew.io",
        approve=True,
        is_simulated=True,
        intervention_documented=False,
        inspection_requirements_satisfied=True,
    )
    assert incomplete.validity_status.value == "REVIEW_REQUIRED"
    assert incomplete.signoff_is_simulated is True

    rejected = pipe.verify_baseline_v2_signoff(
        asset_id="APU-TRN-01",
        baseline_id="BL-APU01-v2",
        verifier_id="admin@lotew.io",
        approve=False,
    )
    assert rejected.validity_status.value == "REVIEW_REQUIRED"
    assert rejected.maturation_stage == "STAGE_2_REVIEW_REQUIRED"
    assert len(written_rows) == 2
    table, payload, upsert = written_rows[-1]
    assert table == "baseline_versions"
    assert upsert is True
    assert "signoff_actor" not in payload
    assert payload["representation"]["signoff_actor"] == "admin@lotew.io"
    assert payload["representation"]["maturation_stage"] == "STAGE_2_REVIEW_REQUIRED"
