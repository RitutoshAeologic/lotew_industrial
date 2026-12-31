"""
Appendix A (A01-A10) Compliance & Workflow Realignment Test Suite.
Verifies causal evidence, channel fault preservation, baseline validity,
provenance-group dependency, action-specific verdicts, time-expiry reassessment,
RFC 8785 SHA-256 chain tamper detection, and tenant/error isolation.
"""

from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from app.models.authority import (
    ActionEvaluationRequest,
    AuthorityVerdict,
    BaselineRecord,
    BaselineValidityStatus,
    CausalObservationInput,
    ChainVerificationRequest,
    ChannelReading,
    ProposedActionType,
)
from app.services.authority_engine import AuthorityEngine, evaluate_baseline_validity


def _obs(
    cycle_id: int,
    t: datetime,
    ps1: float = 145.0,
    fs1: float = 17.5,
    ts1: float = 37.5,
    tenant_id: str = "TEN-DEMO-YARD-01",
    asset_id: str = "EX-204",
    ps1_fault: bool = False,
    provenance_group: str = "PLC_GATEWAY_01",
    inspection: bool = False,
    inspection_group: str = "INDEPENDENT_TECH_01",
) -> CausalObservationInput:
    return CausalObservationInput(
        tenant_id=tenant_id,
        asset_id=asset_id,
        cycle_id=cycle_id,
        event_time=t,
        ingestion_time=t + timedelta(seconds=2),
        available_time=t + timedelta(seconds=5),
        channels=[
            ChannelReading(
                channel="PS1",
                value=None if ps1_fault else ps1,
                unit="bar",
                provenance_group=provenance_group,
                is_fault=ps1_fault,
                fault_code="-999.0_DISCONNECT" if ps1_fault else None,
            ),
            ChannelReading(channel="FS1", value=fs1, unit="L/min", provenance_group=provenance_group),
            ChannelReading(channel="TS1", value=ts1, unit="degC", provenance_group=provenance_group),
        ],
        independent_inspection_present=inspection,
        inspection_provenance_group=inspection_group if inspection else None,
    )


def test_a01_causal_replay_equivalence():
    """A01: Evaluation at T must be identical when all observations available after T are removed."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    cutoff = t0 + timedelta(minutes=10, seconds=10)

    obs_before = [_obs(1810, t0 + timedelta(minutes=9)), _obs(1811, t0 + timedelta(minutes=10))]
    obs_after = [_obs(1826, t0 + timedelta(minutes=25), ps1=0.0, fs1=0.0)]

    r_with_future = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="TEN-DEMO-YARD-01",
            asset_id="EX-204",
            proposed_action=ProposedActionType.INSPECT_PUMP,
            cutoff_time=cutoff,
            cutoff_cycle=1811,
            observations=obs_before + obs_after,
        )
    )
    r_without_future = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="TEN-DEMO-YARD-01",
            asset_id="EX-204",
            proposed_action=ProposedActionType.INSPECT_PUMP,
            cutoff_time=cutoff,
            cutoff_cycle=1811,
            observations=obs_before,
        )
    )
    assert r_with_future.verdict == r_without_future.verdict == AuthorityVerdict.ACT
    assert r_with_future.canonical_data_sha256 == r_without_future.canonical_data_sha256


def test_a02_corrupted_channel_preserves_usable_channels():
    """A02: Disconnect fault in PS1 preserves FS1 & TS1 and flags missing PS1 rather than crashing or returning ACT."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    res = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="TEN-DEMO-YARD-01",
            asset_id="EX-204",
            proposed_action=ProposedActionType.INSPECT_PUMP,
            cutoff_time=t0 + timedelta(seconds=10),
            cutoff_cycle=1811,
            observations=[_obs(1811, t0, ps1_fault=True, fs1=17.5, ts1=37.5)],
        )
    )
    assert res.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert "VALID_CHANNEL:PS1" in res.missing_evidence
    assert "PS1(-999.0_DISCONNECT)" in res.excluded_fault_channels
    assert any(item.startswith("FS1=17.5") for item in res.evidence_available)


def test_a03_baseline_stability_not_verified_health_and_repair_review():
    """A03: 10 stable unverified cycles != VERIFIED; unknown drift stays UNKNOWN; repair triggers REVIEW_REQUIRED."""
    b = BaselineRecord(
        baseline_id="BL-1",
        asset_id="EX-204",
        tenant_id="TEN-DEMO-YARD-01",
        baseline_origin="Bench handover",
        operating_regime="Standard",
        drift_status="0.0",
        stable_cycles_observed=10,
        independently_verified=False,
    )
    checked = evaluate_baseline_validity(b, repair_occurred=False)
    assert checked.validity_status == BaselineValidityStatus.UNVERIFIED_STABILITY
    assert checked.drift_status == "UNKNOWN"

    b_verified = checked.model_copy(update={"independently_verified": True})
    repaired = evaluate_baseline_validity(b_verified, repair_occurred=True)
    assert repaired.validity_status == BaselineValidityStatus.REVIEW_REQUIRED
    assert repaired.independently_verified is False


def test_a05_provenance_group_dependency():
    """A05: Multiple sensors on the same PLC_GATEWAY_01 count as 1 source, not independent corroboration."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    # Inspection flagged from SAME PLC gateway cannot satisfy independent inspection
    res = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="TEN-DEMO-YARD-01",
            asset_id="EX-204",
            proposed_action=ProposedActionType.REPLACE_PUMP,
            cutoff_time=t0 + timedelta(seconds=10),
            cutoff_cycle=1811,
            observations=[
                _obs(1811, t0, provenance_group="PLC_GATEWAY_01", inspection=True, inspection_group="PLC_GATEWAY_01")
            ],
        )
    )
    assert res.independent_sources_count == 1
    assert res.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert any("INDEPENDENT_PHYSICAL_INSPECTION" in m for m in res.missing_evidence)


def test_a06_high_state_confidence_cannot_override_missing_inspection():
    """A06: High descriptive state_confidence (0.99) cannot produce ACT when mandatory inspection is missing."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    obs = [_obs(1808 + i, t0 + timedelta(minutes=i), ps1=144.0, fs1=17.0) for i in range(4)]
    res = engine.evaluate(
        ActionEvaluationRequest(
            tenant_id="TEN-DEMO-YARD-01",
            asset_id="EX-204",
            proposed_action=ProposedActionType.REPLACE_PUMP,
            cutoff_time=t0 + timedelta(minutes=4),
            cutoff_cycle=1811,
            observations=obs,
            state_confidence=0.99,
        )
    )
    assert res.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert any("INDEPENDENT_PHYSICAL_INSPECTION" in m for m in res.missing_evidence)


def test_a07_three_verdicts_one_evidence():
    """A07: Same evidence yields INSPECT=ACT, REPLACE=GET_MORE_EVIDENCE, CONTINUE=WAIT (no permission)."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    obs = [_obs(1811, t0, ps1=145.0, fs1=17.5)]
    verified_baseline = BaselineRecord(
        baseline_id="BL-V",
        asset_id="EX-204",
        tenant_id="TEN-DEMO-YARD-01",
        baseline_origin="Verified bench",
        operating_regime="Standard",
        validity_status=BaselineValidityStatus.VERIFIED,
        independently_verified=True,
    )

    r_inspect = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01", asset_id="EX-204",
        proposed_action=ProposedActionType.INSPECT_PUMP, cutoff_time=t0 + timedelta(seconds=10), cutoff_cycle=1811, observations=obs
    ))
    r_replace = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01", asset_id="EX-204",
        proposed_action=ProposedActionType.REPLACE_PUMP, cutoff_time=t0 + timedelta(seconds=10), cutoff_cycle=1811, observations=obs
    ))
    r_continue = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01", asset_id="EX-204",
        proposed_action=ProposedActionType.CONTINUE_OPERATION,
        cutoff_time=t0 + timedelta(seconds=10),
        cutoff_cycle=1811,
        observations=obs,
        baseline=verified_baseline,
    ))

    assert r_inspect.verdict == AuthorityVerdict.ACT
    assert r_replace.verdict == AuthorityVerdict.GET_MORE_EVIDENCE
    assert r_continue.verdict == AuthorityVerdict.WAIT
    assert r_continue.does_not_authorize_operation is True


def test_a08_reassessment_and_time_expiry():
    """A08: ACT -> time expires (no new reading) -> GET_MORE_EVIDENCE -> fresh reading -> new ACT with new ID."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    obs1 = [_obs(1811, t0, ps1=145.0, fs1=17.5)]

    r1 = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01", asset_id="EX-204",
        proposed_action=ProposedActionType.INSPECT_PUMP, cutoff_time=t0 + timedelta(minutes=5), cutoff_cycle=1811, observations=obs1
    ))
    assert r1.verdict == AuthorityVerdict.ACT

    # 2 hours pass without new readings (> 3600s TTL)
    r2_expired = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01", asset_id="EX-204",
        proposed_action=ProposedActionType.INSPECT_PUMP, cutoff_time=t0 + timedelta(hours=2), cutoff_cycle=1811, observations=obs1
    ))
    assert r2_expired.verdict == AuthorityVerdict.GET_MORE_EVIDENCE

    # Fresh reading arrives
    obs2 = obs1 + [_obs(1812, t0 + timedelta(hours=2), ps1=144.5, fs1=17.2)]
    r3_restored = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01", asset_id="EX-204",
        proposed_action=ProposedActionType.INSPECT_PUMP, cutoff_time=t0 + timedelta(hours=2, seconds=10), cutoff_cycle=1812, observations=obs2
    ))
    assert r3_restored.verdict == AuthorityVerdict.ACT
    assert r3_restored.evaluation_id != r1.evaluation_id


def test_a09_canonical_hash_chain_and_tamper_detection():
    """A09: 64-char SHA-256 chain passes intact, and fails on 1-byte tamper, reorder, or removal."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    obs = [_obs(1811, t0)]

    r1 = engine.evaluate(ActionEvaluationRequest(
        proposed_action=ProposedActionType.INSPECT_PUMP, cutoff_time=t0 + timedelta(seconds=10), cutoff_cycle=1811, observations=obs
    ), block_index=1)
    r2 = engine.evaluate(ActionEvaluationRequest(
        proposed_action=ProposedActionType.REPLACE_PUMP, cutoff_time=t0 + timedelta(seconds=10), cutoff_cycle=1811, observations=obs
    ), previous_hash=r1.block_hash, block_index=2)

    assert len(r1.canonical_data_sha256) == 64
    assert len(r2.block_hash) == 64

    ok = engine.verify_chain(ChainVerificationRequest(records=[r1, r2], trusted_head_hash=r2.block_hash))
    assert ok.verified is True

    # 1-byte tamper in rationale
    r1_tampered = r1.model_copy(update={"rationale": r1.rationale + "!"})
    fail_tamper = engine.verify_chain(ChainVerificationRequest(records=[r1_tampered, r2], trusted_head_hash=r2.block_hash))
    assert fail_tamper.verified is False

    # Reorder
    fail_reorder = engine.verify_chain(ChainVerificationRequest(records=[r2, r1], trusted_head_hash=r2.block_hash))
    assert fail_reorder.verified is False

    # Remove last entry against trusted head
    fail_removed = engine.verify_chain(ChainVerificationRequest(records=[r1], trusted_head_hash=r2.block_hash))
    assert fail_removed.verified is False


def test_a10_tenant_isolation_and_engine_error_safety(client: TestClient):
    """A10: Other tenant data cannot enter evaluation; engine failure returns ENGINE_ERROR (never ACT)."""
    engine = AuthorityEngine()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    other_tenant_obs = [_obs(1811, t0, tenant_id="TEN-OTHER-99")]

    res_isolated = engine.evaluate(ActionEvaluationRequest(
        tenant_id="TEN-DEMO-YARD-01",
        proposed_action=ProposedActionType.INSPECT_PUMP,
        cutoff_time=t0 + timedelta(seconds=10),
        cutoff_cycle=1811,
        observations=other_tenant_obs,
    ))
    assert res_isolated.verdict == AuthorityVerdict.GET_MORE_EVIDENCE

    res_err = engine.evaluate(ActionEvaluationRequest(
        proposed_action=ProposedActionType.INSPECT_PUMP,
        cutoff_time=t0 + timedelta(seconds=10),
        cutoff_cycle=1811,
        observations=[],
        simulate_engine_failure=True,
    ))
    assert res_err.verdict == AuthorityVerdict.ENGINE_ERROR
    assert res_err.does_not_authorize_operation is True

    # Verify MetroPT-3 live API endpoints
    replay_resp = client.post("/api/v1/industrial/replay/evaluate", json={
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "cutoff_cycle": 4,
        "scenario_id": "SCENARIO_A",
    })
    assert replay_resp.status_code == 200
    body = replay_resp.json()
    assert body["verdict"] == "ACT"
    assert len(body["evaluations_by_action"]) == 4
    assert "DENY" not in body["verdict"]
    assert "Allianz" not in str(body)


def test_a02_and_a04_full_8_stage_pipeline_and_outcome_isolation():
    """End-to-end Quality Gate -> Backbone -> Industrial SPIN -> Authority -> Outcome append without mutating hash."""
    from app.models.authority import LaterOutcomeEvent
    from app.services.industrial_pipeline import IndustrialPipelineService

    pipeline = IndustrialPipelineService()
    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)

    # 1. Baseline cycle 1665
    res1 = pipeline.execute_end_to_end(
        obs=_obs(1665, t0, ps1=155.0, fs1=19.2, ts1=34.0),
        proposed_action=ProposedActionType.INSPECT_PUMP,
    )
    assert res1.quality_gate.status == "ACCEPTED"
    assert res1.spin_result.measured_state == "STABLE"
    assert res1.decision_record.verdict == AuthorityVerdict.WAIT

    # 2. A02: Idempotent identical retry vs Conflicting duplicate
    qg_retry = pipeline.run_quality_gate(
        "TEN-DEMO-YARD-01", "EX-204", 1665, t0, _obs(1665, t0, ps1=155.0, fs1=19.2, ts1=34.0).channels
    )
    assert qg_retry.status == "DUPLICATE_IDEMPOTENT"

    qg_conflict = pipeline.run_quality_gate(
        "TEN-DEMO-YARD-01", "EX-204", 1665, t0, _obs(1665, t0, ps1=120.0, fs1=19.2, ts1=34.0).channels
    )
    assert qg_conflict.status == "CONFLICTING_DUPLICATE"
    assert qg_conflict.http_status == 409

    # 3. A02: Non-monotonic timestamp dropped at gateway (zero DB write)
    qg_non_mono = pipeline.run_quality_gate(
        "TEN-DEMO-YARD-01", "EX-204", 1666, t0 - timedelta(minutes=5),
        _obs(1666, t0 - timedelta(minutes=5)).channels, last_event_time=t0
    )
    assert qg_non_mono.status == "GATEWAY_DROP_422"
    assert qg_non_mono.db_table is None

    # 4. A04: Abrupt but physically possible drop preserved in Transition & SPIN -> ACT for Inspection
    res2 = pipeline.execute_end_to_end(
        obs=_obs(1666, t0 + timedelta(minutes=1), ps1=139.0, fs1=19.2, ts1=34.0),
        proposed_action=ProposedActionType.INSPECT_PUMP,
    )
    assert res2.transition_record.delta_vs_previous["PS1"] == -16.0
    assert any(e.evaluator == "TransitionPlausibilityEvaluator" and e.status == "WARN" for e in res2.spin_result.evaluator_outputs)
    assert res2.decision_record.verdict == AuthorityVerdict.ACT

    # 5. A09/A10: Append later outcome without mutating sealed canonical SHA-256
    orig_sha = res2.decision_record.canonical_data_sha256
    updated = pipeline.append_later_outcome(
        res2.decision_record.record_id,
        LaterOutcomeEvent(event_type="OUTCOME_OBSERVED", detail="Inspection confirmed wear.", recorded_by="TECH-DEMO-1"),
    )
    assert updated.canonical_data_sha256 == orig_sha
    assert "OUTCOME_OBSERVED" in updated.later_outcome


def test_workspace_crud_and_scenarios_b_c(client: TestClient):
    """Verify all new UI domain endpoints and MetroPT-3 Scenario B / C replay evaluation."""
    assert client.get("/api/v1/industrial/admin/overview").status_code == 200
    assert len(client.get("/api/v1/industrial/tenants").json()) >= 3
    ds = client.get("/api/v1/industrial/datasets").json()
    assert ds["active_profile_id"] == "metropt3_air_compressor"
    assert "MetroPT-3" in ds["pilot_enabled"]
    assert len(ds["datasets"]) >= 1
    ds_all = client.get("/api/v1/industrial/datasets?include_deferred=true").json()
    assert len(ds_all["datasets"]) == 4
    assert client.get("/api/v1/industrial/assets/APU-TRN-01/baseline").json()["asset_id"] == "APU-TRN-01"
    assert client.get("/api/v1/industrial/assets/APU-TRN-01/telemetry").json()["source_count"] == 1
    assert len(client.get("/api/v1/industrial/users").json()) >= 4
    assert len(client.get("/api/v1/industrial/claims").json()) >= 3
    assert client.get("/api/v1/industrial/operations/expiry-status?asset_id=APU-TRN-01").status_code == 200

    # Scenario B (Jul 15-16): >900s silence gap at cutoff window 4 expires -> GET_MORE_EVIDENCE
    sb = client.post("/api/v1/industrial/replay/evaluate", json={"scenario_id": "SCENARIO_B", "cutoff_cycle": 4})
    assert sb.status_code == 200
    assert sb.json()["verdict"] == "GET_MORE_EVIDENCE"

    # Scenario C (Jun 5-8): cutoff window 6 post-repair verified BL-v2 -> ACT for Return to Service
    sc = client.post("/api/v1/industrial/replay/evaluate", json={"scenario_id": "SCENARIO_C", "cutoff_cycle": 6})
    assert sc.status_code == 200
    assert sc.json()["verdict"] == "ACT"

    # Pre-seeded records available immediately & /authority/evaluate -> /records/{id}/outcomes works without 404
    recs = client.get("/api/v1/industrial/records")
    assert recs.status_code == 200
    assert len(recs.json()) >= 4

    t0 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    obs_4 = [_obs(1809 + i, t0 + timedelta(minutes=i), ps1=145.0, fs1=17.5, inspection=True) for i in range(4)]
    ev_resp = client.post("/api/v1/industrial/authority/evaluate", json={
        "tenant_id": "TEN-DEMO-YARD-01",
        "asset_id": "EX-204",
        "proposed_action": "REPLACE_PUMP",
        "cutoff_cycle": 1812,
        "cutoff_time": (t0 + timedelta(minutes=4)).isoformat(),
        "observations": [o.model_dump(mode="json") for o in obs_4],
    })
    assert ev_resp.status_code == 200
    assert ev_resp.json()["verdict"] == "ACT"
    rec_id = ev_resp.json()["record_id"]

    out_resp = client.post(f"/api/v1/industrial/records/{rec_id}/outcomes", json={
        "event_type": "EXECUTION_CONFIRMED",
        "detail": "Service visit confirmed.",
        "recorded_by": "operator@contractor.example.test",
    })
    assert out_resp.status_code == 200
    assert "EXECUTION_CONFIRMED" in out_resp.json()["later_outcome"]


def test_fusion_cleanup_spike_clamping_and_signal_artifact():
    """Verify rolling-median spike clamping records clamped_channels & delta while preserving raw_deltas and SignalArtifact."""
    from app.services.industrial_pipeline import IndustrialPipelineService

    pipeline = IndustrialPipelineService()
    t0 = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    # Seed 3 clean cycles (TS1: 81, 82, 82)
    for idx, temp in enumerate((81.0, 82.0, 82.0)):
        res = pipeline.execute_end_to_end(
            obs=_obs(2000 + idx, t0 + timedelta(minutes=idx), ps1=155.0, fs1=19.2, ts1=temp),
            proposed_action=ProposedActionType.INSPECT_PUMP,
        )
        assert res.cleanup_audit.clamped_channels == []
        assert res.signal_artifact is not None

    # 4th cycle has an isolated +18 spike on TS1 (100.0 vs median 82.0)
    spike_res = pipeline.execute_end_to_end(
        obs=_obs(2003, t0 + timedelta(minutes=3), ps1=155.0, fs1=19.2, ts1=100.0),
        proposed_action=ProposedActionType.INSPECT_PUMP,
    )
    assert "TS1" in spike_res.cleanup_audit.clamped_channels
    detail = spike_res.cleanup_audit.clamped_details["TS1"]
    assert detail["raw_value"] == 100.0
    assert detail["cleaned_value"] == 82.0
    assert detail["delta"] == -18.0
    assert detail["cleanup_method"] == "ROLLING_MEDIAN"
    assert spike_res.cleanup_audit.raw_transition_preserved is True
    assert spike_res.cleanup_audit.raw_deltas["TS1"] == 18.0

    sig = spike_res.signal_artifact
    assert sig is not None
    assert sig.measurements["TS1"] == 82.0
    assert sig.cleanup_summary["cleanup_applied"] is True
    assert sig.cleanup_summary["clamped_channels"] == ["TS1"]
    assert sig.raw_deltas["TS1"] == 18.0
    assert spike_res.backbone_event.measurements["TS1"] == 82.0


def test_signal_artifact_baseline_context_guardrails():
    """Verify baseline_context computes % ratios only for VERIFIED baselines and skips near-zero/bool channels."""
    from app.models.authority import BaselineRecord, BaselineValidityStatus, ChannelReading
    from app.services.industrial_pipeline import IndustrialPipelineService

    pipeline = IndustrialPipelineService()
    t0 = datetime(2024, 1, 1, 14, 0, 0, tzinfo=timezone.utc)

    unverified_bl = BaselineRecord(
        baseline_id="BL-UNV",
        asset_id="EX-204",
        tenant_id="TEN-DEMO-YARD-01",
        baseline_origin="Handover",
        operating_regime="LOADED",
        independently_verified=False,
        reference_channels={"PS1": 150.0, "TS1": 40.0},
    )
    res_unv = pipeline.execute_end_to_end(
        obs=_obs(3000, t0, ps1=165.0, fs1=19.2, ts1=36.0),
        proposed_action=ProposedActionType.INSPECT_PUMP,
        baseline=unverified_bl,
    )
    assert res_unv.signal_artifact is not None
    assert res_unv.signal_artifact.baseline_status == BaselineValidityStatus.UNVERIFIED_STABILITY.value
    assert res_unv.signal_artifact.baseline_context is None

    verified_bl = BaselineRecord(
        baseline_id="BL-VER",
        asset_id="EX-204",
        tenant_id="TEN-DEMO-YARD-01",
        baseline_origin="Verified Handover",
        operating_regime="LOADED",
        independently_verified=True,
        signoff_actor="chief.engineer@example.test",
        reference_channels={"PS1": 150.0, "TS1": 40.0, "DV_pressure": -0.02, "COMP": 0.0},
    )
    obs_ver = _obs(3001, t0 + timedelta(minutes=1), ps1=165.0, fs1=19.2, ts1=36.0)
    obs_ver.channels.extend([
        ChannelReading(channel="DV_pressure", value=1.5, unit="bar", provenance_group="PLC_GATEWAY_01"),
        ChannelReading(channel="COMP", value=1.0, unit="bool", provenance_group="PLC_GATEWAY_01"),
    ])
    res_ver = pipeline.execute_end_to_end(
        obs=obs_ver,
        proposed_action=ProposedActionType.INSPECT_PUMP,
        baseline=verified_bl,
    )
    assert res_ver.signal_artifact is not None
    assert res_ver.signal_artifact.baseline_status == BaselineValidityStatus.VERIFIED.value
    ctx = res_ver.signal_artifact.baseline_context
    assert ctx is not None
    assert ctx["PS1_relative_to_baseline"] == 0.1
    assert ctx["TS1_relative_to_baseline"] == -0.1
    assert "DV_pressure_relative_to_baseline" not in ctx
    assert "COMP_relative_to_baseline" not in ctx


def test_backbone_multi_asset_isolation_and_artifact_links():
    """Verify Backbone events & transitions are scoped per (tenant_id, asset_id) and linked to SignalArtifact."""
    from app.models.authority import CausalObservationInput, ChannelReading
    from app.services.industrial_pipeline import IndustrialPipelineService

    pipeline = IndustrialPipelineService()
    t0 = datetime(2024, 2, 1, 10, 0, 0, tzinfo=timezone.utc)

    def _make(tid: str, aid: str, cyc: int, ts: datetime, ps1: float):
        return CausalObservationInput(
            tenant_id=tid,
            asset_id=aid,
            cycle_id=cyc,
            event_time=ts,
            ingestion_time=ts,
            available_time=ts,
            channels=[ChannelReading(channel="PS1", value=ps1, unit="bar", provenance_group="PLC_GATEWAY_01")],
        )

    # Asset A cycle 1 (PS1=150)
    r_a1 = pipeline.execute_end_to_end(_make("TEN-A", "AST-A", 1, t0, 150.0), ProposedActionType.INSPECT_PUMP)
    assert r_a1.backbone_event.prev_event_id is None
    assert r_a1.backbone_event.artifact_id == r_a1.signal_artifact.artifact_id
    assert r_a1.transition_record.prev_record_id is None
    assert r_a1.transition_record.artifact_id == r_a1.signal_artifact.artifact_id

    # Asset B cycle 1 (interleaved at earlier timestamp — must NOT be dropped by Asset A's timestamp!)
    r_b1 = pipeline.execute_end_to_end(_make("TEN-B", "AST-B", 1, t0 - timedelta(minutes=5), 200.0), ProposedActionType.INSPECT_PUMP)
    assert r_b1.backbone_event is not None
    assert r_b1.backbone_event.prev_event_id is None
    assert r_b1.transition_record.prev_record_id is None
    assert r_b1.transition_record.delta_vs_previous == {}

    # Asset A cycle 2 (PS1=140, 300s after Asset A cycle 1 -> delta=-10, prev=r_a1, NOT r_b1!)
    r_a2 = pipeline.execute_end_to_end(_make("TEN-A", "AST-A", 2, t0 + timedelta(minutes=5), 140.0), ProposedActionType.INSPECT_PUMP)
    assert r_a2.backbone_event.prev_event_id == r_a1.backbone_event.event_id
    assert r_a2.transition_record.prev_record_id == r_a1.transition_record.transition_id
    assert r_a2.transition_record.from_cycle == 1
    assert r_a2.transition_record.delta_vs_previous["PS1"] == -10.0
    assert r_a2.transition_record.slew_rate_per_sec["PS1"] == round(-10.0 / 300.0, 6)



