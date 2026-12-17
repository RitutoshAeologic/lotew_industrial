"""
Tests for Self-Serve Dynamic CSV Onboarding & Column-Mapper Wizard
and Claim-Scoped Causal Replay APIs.
"""


SAMPLE_CSV = (
    "timestamp,discharge_pressure_bar,winding_temp_c,motor_amp\n"
    "2026-06-01T10:00:00Z,8.4,62.5,5.9\n"
    "2026-06-01T10:01:00Z,8.2,63.1,6.0\n"
    "2026-06-01T10:06:00Z,7.9,65.4,6.1\n"
)


def test_preview_save_and_ingest_dynamic_csv(client):
    # 1. Preview CSV
    prev_res = client.post(
        "/api/v1/industrial/datasets/preview-csv",
        files={"file": ("turbine_sample.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert prev_res.status_code == 200, prev_res.text
    prev = prev_res.json()
    assert prev["detected_timestamp_col"] == "timestamp"
    assert prev["inferred_types"]["discharge_pressure_bar"] == "number"
    assert prev["row_count_sampled"] == 3

    # 2. Save custom dataset profile
    prof_res = client.post(
        "/api/v1/industrial/datasets/profiles",
        json={
            "display_name": "Plant Chiller Custom Pump",
            "asset_class": "INDUSTRIAL_CHILLER",
            "timestamp_col": "timestamp",
            "window_seconds": 300,
            "channels": [
                {"channel_name": "discharge_pressure_bar", "unit": "bar", "role": "primary", "safe_min": 6.0, "safe_max": 10.0},
                {"channel_name": "winding_temp_c", "unit": "degC", "role": "primary", "safe_min": 20.0, "safe_max": 80.0},
                {"channel_name": "motor_amp", "unit": "A", "role": "secondary", "safe_min": 3.0, "safe_max": 9.0},
            ],
            "activate": False,
        },
    )
    assert prof_res.status_code == 200, prof_res.text
    profile_id = prof_res.json()["profile"]["profile_id"]
    assert profile_id == "plant_chiller_custom_pump"

    # 3. Ingest CSV against custom profile
    ing_res = client.post(
        f"/api/v1/industrial/datasets/profiles/{profile_id}/ingest-csv",
        data={
            "tenant_id": "metro_porto",
            "asset_id": "CHL-CUSTOM-01",
            "asset_type": "Industrial Chiller Unit",
            "timestamp_col": "timestamp",
            "window_seconds": "300",
            "register_asset": "true",
            "channel_mappings_json": (
                '[{"csv_col":"discharge_pressure_bar","channel_name":"discharge_pressure_bar","unit":"bar"},'
                '{"csv_col":"winding_temp_c","channel_name":"winding_temp_c","unit":"degC"},'
                '{"csv_col":"motor_amp","channel_name":"motor_amp","unit":"A"}]'
            ),
        },
        files={"file": ("turbine_sample.csv", SAMPLE_CSV.encode("utf-8"), "text/csv")},
    )
    assert ing_res.status_code == 200, ing_res.text
    ing = ing_res.json()
    assert ing["rows_ingested"] == 3
    assert ing["windows_created"] >= 2

    # 4. Verify live telemetry endpoint renders custom CSV channels even when UI passes ?episode=APR_18
    tel_res = client.get("/api/v1/industrial/assets/CHL-CUSTOM-01/telemetry?episode=APR_18")
    assert tel_res.status_code == 200, tel_res.text
    tel = tel_res.json()
    assert tel["profile_id"] == "plant_chiller_custom_pump"
    ch_names = {c["channel"] for c in tel["channels"]}
    assert "discharge_pressure_bar" in ch_names
    assert "winding_temp_c" in ch_names
    assert "TP2" not in ch_names


def test_claim_scoped_timeline_and_causal_replay(unauth_client, auth_headers_for):
    ins1_headers = auth_headers_for(
        role="insurer",
        email="claims@metro-insurer.example.test",
        tenant_id="INS-METRO-01",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-METRO-01",
    )

    tl_res = unauth_client.get(
        "/api/v1/industrial/claims/CLM-APUTRN01-2020-04/timeline",
        headers=ins1_headers,
    )
    assert tl_res.status_code == 200, tl_res.text
    tl = tl_res.json()
    assert tl["claim"]["assigned_insurer_id"] == "INS-METRO-01"
    assert tl["allowed_window"]["replay_scope"] == "CLAIM_WINDOW_ONLY"
    assert len(tl["frames"]) >= 1

    cutoff_ts = tl["frames"][0]["timestamp"]
    eval_res = unauth_client.post(
        "/api/v1/industrial/replay/evaluate-claim",
        headers=ins1_headers,
        json={
            "claim_id": "CLM-APUTRN01-2020-04",
            "cutoff_time": cutoff_ts,
            "proposed_action": "CONTINUE_OPERATION",
        },
    )
    assert eval_res.status_code == 200, eval_res.text
    assert eval_res.json()["causal_observations_used"] >= 1
    assert eval_res.json()["decision"]["verdict"] in ("ACT", "WAIT", "GET MORE EVIDENCE")

    # Out-of-window date must return 400 for CLAIM_WINDOW_ONLY insurer
    oob_res = unauth_client.post(
        "/api/v1/industrial/replay/evaluate-claim",
        headers=ins1_headers,
        json={
            "claim_id": "CLM-APUTRN01-2020-04",
            "cutoff_time": "2020-06-08T12:00:00Z",
            "proposed_action": "CONTINUE_OPERATION",
        },
    )
    assert oob_res.status_code == 400


def test_csv_wizard_duplicate_protection_and_auto_asset_id(client):
    csv_a = (
        "timestamp,pressure_bar,oil_temp_c\n"
        "2026-07-01T08:00:00Z,8.1,59.0\n"
        "2026-07-01T08:01:00Z,8.3,59.4\n"
    ).encode("utf-8")
    csv_b = (
        "timestamp,pressure_bar,oil_temp_c\n"
        "2026-07-02T08:00:00Z,8.6,60.2\n"
        "2026-07-02T08:01:00Z,8.7,60.5\n"
    ).encode("utf-8")

    # 1. Create unique custom profile A
    p1 = client.post(
        "/api/v1/industrial/datasets/profiles",
        json={
            "display_name": "QA Unique Pump Dataset A",
            "asset_class": "CUSTOM_PUMP",
            "timestamp_col": "timestamp",
            "window_seconds": 300,
            "channels": [{"channel_name": "pressure_bar", "unit": "bar", "role": "primary"}],
        },
    )
    assert p1.status_code == 200, p1.text
    prof_id_a = p1.json()["profile"]["profile_id"]

    # 2. Duplicate Display Name must return 409 Conflict (no overwrite)
    p_dup = client.post(
        "/api/v1/industrial/datasets/profiles",
        json={
            "display_name": "qa unique pump dataset a",
            "asset_class": "CUSTOM_PUMP",
            "timestamp_col": "timestamp",
            "window_seconds": 300,
            "channels": [{"channel_name": "pressure_bar", "unit": "bar", "role": "primary"}],
        },
    )
    assert p_dup.status_code == 409

    # 3. Ingest CSV A with asset_name (no explicit asset_id) -> auto-generates AST-... ID
    ing1 = client.post(
        f"/api/v1/industrial/datasets/profiles/{prof_id_a}/ingest-csv",
        data={
            "tenant_id": "metro_porto",
            "asset_name": "Chiller Compressor Alpha",
            "asset_type": "QA Unique Pump Dataset A",
            "timestamp_col": "timestamp",
            "window_seconds": "300",
            "register_asset": "true",
            "channel_mappings_json": '[{"csv_col":"pressure_bar","channel_name":"pressure_bar","unit":"bar"}]',
        },
        files={"file": ("qa_a.csv", csv_a, "text/csv")},
    )
    assert ing1.status_code == 200, ing1.text
    asset_id_a = ing1.json()["asset_id"]
    assert asset_id_a.startswith("AST-")
    assert ing1.json()["asset_name"] == "Chiller Compressor Alpha"

    # 4. Re-previewing exact same CSV A for metro_porto detects duplicate_for_tenant=True
    prev_dup = client.post(
        "/api/v1/industrial/datasets/preview-csv",
        data={"tenant_id": "metro_porto"},
        files={"file": ("qa_a_copy.csv", csv_a, "text/csv")},
    )
    assert prev_dup.status_code == 200
    assert prev_dup.json()["duplicate_for_tenant"] is True
    assert prev_dup.json()["duplicate_asset_id"] == asset_id_a

    # 5. Re-ingesting exact same CSV A for metro_porto returns 409 Conflict
    ing_dup = client.post(
        f"/api/v1/industrial/datasets/profiles/{prof_id_a}/ingest-csv",
        data={
            "tenant_id": "metro_porto",
            "asset_name": "Duplicate Attempt",
            "timestamp_col": "timestamp",
            "window_seconds": "300",
        },
        files={"file": ("qa_a_copy.csv", csv_a, "text/csv")},
    )
    assert ing_dup.status_code == 409

    # 6. A new distinct CSV B for the SAME tenant metro_porto succeeds with distinct profile_id and asset_id
    p2 = client.post(
        "/api/v1/industrial/datasets/profiles",
        json={
            "display_name": "QA Unique Pump Dataset B",
            "asset_class": "CUSTOM_PUMP",
            "timestamp_col": "timestamp",
            "window_seconds": 300,
            "channels": [{"channel_name": "pressure_bar", "unit": "bar", "role": "primary"}],
        },
    )
    assert p2.status_code == 200, p2.text
    prof_id_b = p2.json()["profile"]["profile_id"]
    assert prof_id_b != prof_id_a

    ing2 = client.post(
        f"/api/v1/industrial/datasets/profiles/{prof_id_b}/ingest-csv",
        data={
            "tenant_id": "metro_porto",
            "asset_name": "Chiller Compressor Beta",
            "timestamp_col": "timestamp",
            "window_seconds": "300",
            "register_asset": "true",
            "channel_mappings_json": '[{"csv_col":"pressure_bar","channel_name":"pressure_bar","unit":"bar"}]',
        },
        files={"file": ("qa_b.csv", csv_b, "text/csv")},
    )
    assert ing2.status_code == 200, ing2.text
    assert ing2.json()["asset_id"].startswith("AST-")
    assert ing2.json()["asset_id"] != asset_id_a
