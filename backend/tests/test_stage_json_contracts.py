"""Read-only JSON contract & MetroPT-3 schema tests (Day 1 deliverable)."""

import json
from pathlib import Path
from typing import Any, Dict

from fastapi.testclient import TestClient

from app.main import app


REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = REPO_ROOT / "docs" / "schemas"
SAMPLES_PATH = REPO_ROOT / "docs" / "samples" / "stage_1_to_8_payloads.json"

HYDRAULIC_FORBIDDEN_TOKENS = ("EX-204", "PS1", "FS1", "titan_rentals")


def _load_schema(name: str) -> Dict[str, Any]:
    with open(SCHEMAS_DIR / name, "r", encoding="utf-8") as f:
        return json.load(f)


def _assert_required_keys(payload: Dict[str, Any], schema: Dict[str, Any]) -> None:
    for key in schema.get("required", []):
        assert key in payload, f"Missing required key '{key}' per {schema.get('$id')}"


def _login(client: TestClient, email: str, password: str) -> Dict[str, str]:
    res = client.post(
        "/api/v1/industrial/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_day1_samples_and_schemas_exist() -> None:
    assert SAMPLES_PATH.exists(), "stage_1_to_8_payloads.json must exist"
    for schema_name in (
        "telemetry_feed.schema.json",
        "decision_record.schema.json",
        "expiry_status.schema.json",
        "claim_replay.schema.json",
    ):
        schema = _load_schema(schema_name)
        assert schema.get("$schema") == "https://json-schema.org/draft/2020-12/schema"


def test_metropt3_telemetry_contract_no_hydraulic_fallback() -> None:
    client = TestClient(app)
    hdr = _login(client, "operator@metro-ops.example.test", "LotewOper!2026")
    res = client.get(
        "/api/v1/industrial/assets/APU-TRN-01/telemetry?episode=APR_18",
        headers=hdr,
    )
    assert res.status_code == 200
    body = res.json()
    _assert_required_keys(body, _load_schema("telemetry_feed.schema.json"))
    assert body["asset_id"] == "APU-TRN-01"
    assert body["profile_id"] == "metropt3_air_compressor"

    serialized = json.dumps(body)
    for forbidden in HYDRAULIC_FORBIDDEN_TOKENS:
        assert forbidden not in serialized, f"Hydraulic fallback '{forbidden}' leaked into MetroPT-3 telemetry"


def test_authority_evaluate_three_verdicts_contract() -> None:
    client = TestClient(app)
    hdr = _login(client, "operator@metro-ops.example.test", "LotewOper!2026")
    schema = _load_schema("decision_record.schema.json")

    def ch(vals: Dict[str, float]):
        units = {"TP2": "bar", "TP3": "bar", "Oil_temperature": "C", "Motor_current": "A", "DV_pressure": "bar"}
        return [
            {"channel": k, "value": v, "unit": units.get(k, "bool"), "provenance_group": "APU_PLC_01", "is_fault": False}
            for k, v in vals.items()
        ]

    # 1. ACT (Inspect Compressor)
    r_act = client.post(
        "/api/v1/industrial/authority/evaluate",
        headers=hdr,
        json={
            "tenant_id": "metro_porto",
            "asset_id": "APU-TRN-01",
            "profile_id": "metropt3_air_compressor",
            "proposed_action": "INSPECT_COMPRESSOR",
            "cutoff_time": "2020-04-18T14:25:00Z",
            "cutoff_cycle": 1085,
            "ttl_seconds": 900,
            "observations": [{
                "observation_id": "OBS-C-ACT",
                "tenant_id": "metro_porto",
                "asset_id": "APU-TRN-01",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "LOADED",
                "cycle_id": 1085,
                "event_time": "2020-04-18T14:22:00Z",
                "documented_time": "2020-04-18T14:22:02Z",
                "ingestion_time": "2020-04-18T14:22:04Z",
                "available_time": "2020-04-18T14:22:05Z",
                "channels": ch({"TP2": 7.12, "TP3": 8.45, "Oil_temperature": 76.8, "Motor_current": 7.25, "DV_pressure": 1.35, "COMP": 0.0, "LPS": 0.0, "Oil_level": 1.0}),
            }],
        },
    )
    assert r_act.status_code == 200
    act_body = r_act.json()
    _assert_required_keys(act_body, schema)
    assert act_body["verdict"] == "ACT"
    assert len(act_body["canonical_data_sha256"]) == 64

    # 2. WAIT (documented active maintenance hold + LOADED anomaly with verified baseline)
    r_wait = client.post(
        "/api/v1/industrial/authority/evaluate",
        headers=hdr,
        json={
            "tenant_id": "metro_porto",
            "asset_id": "APU-TRN-01",
            "profile_id": "metropt3_air_compressor",
            "proposed_action": "CONTINUE_OPERATION",
            "cutoff_time": "2020-06-06T12:00:00Z",
            "cutoff_cycle": 2010,
            "ttl_seconds": 900,
            "baseline": {
                "baseline_id": "BL-APUTRN01-v1",
                "asset_id": "APU-TRN-01",
                "tenant_id": "metro_porto",
                "profile_id": "metropt3_air_compressor",
                "baseline_origin": "COMMISSIONING_HANDOVER",
                "operating_regime": "LOADED",
                "baseline_version": "v1",
                "validity_status": "VERIFIED",
                "drift_status": "NONE",
                "stable_cycles_observed": 12,
                "clean_active_windows": 6,
                "required_active_windows": 6,
                "independently_verified": True,
                "maturation_stage": "STAGE_2_VERIFIED",
            },
            "observations": [{
                "observation_id": "OBS-C-WAIT",
                "tenant_id": "metro_porto",
                "asset_id": "APU-TRN-01",
                "profile_id": "metropt3_air_compressor",
                "operating_context": "LOADED",
                "cycle_id": 2010,
                "event_time": "2020-06-06T11:55:00Z",
                "documented_time": "2020-06-06T11:55:02Z",
                "ingestion_time": "2020-06-06T11:55:04Z",
                "available_time": "2020-06-06T11:55:05Z",
                "channels": ch({"TP2": 6.2, "TP3": 7.1, "Oil_temperature": 78.0, "Motor_current": 7.3, "DV_pressure": 1.4, "COMP": 0.0, "LPS": 1.0, "Oil_level": 1.0}),
            }],
        },
    )
    assert r_wait.status_code == 200
    wait_body = r_wait.json()
    _assert_required_keys(wait_body, schema)
    assert wait_body["verdict"] == "WAIT"
    assert wait_body["does_not_authorize_operation"] is True


def test_expiry_status_and_claim_replay_contracts() -> None:
    client = TestClient(app)
    op_hdr = _login(client, "operator@metro-ops.example.test", "LotewOper!2026")
    ins_hdr = _login(client, "claims@metro-insurer.example.test", "LotewIns1!2026")

    r_exp = client.get("/api/v1/industrial/operations/expiry-status", headers=op_hdr)
    assert r_exp.status_code == 200
    exp_body = r_exp.json()
    _assert_required_keys(exp_body, _load_schema("expiry_status.schema.json"))
    assert exp_body["ttl_seconds"] == 900

    r_rep = client.post(
        "/api/v1/industrial/replay/evaluate-claim",
        headers=ins_hdr,
        json={
            "claim_id": "CLM-APUTRN01-2020-04",
            "cutoff_time": "2020-04-18T14:25:00Z",
            "proposed_action": "INSPECT_COMPRESSOR",
        },
    )
    assert r_rep.status_code == 200
    rep_body = r_rep.json()
    _assert_required_keys(rep_body, _load_schema("claim_replay.schema.json"))
    _assert_required_keys(rep_body["decision"], _load_schema("decision_record.schema.json"))
