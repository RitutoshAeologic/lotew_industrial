"""
Tests for Invite-Only Auth, 5-Role RBAC, Platform vs Tenant User Isolation,
Gmail SMTP Template Rendering, Password Reset, and Insurer Claim Scoping.
"""

import pytest

from app.services.email_service import render_invite_email


def test_unauthenticated_endpoints_return_401(unauth_client):
    for path in (
        "/api/v1/industrial/admin/overview",
        "/api/v1/industrial/users",
        "/api/v1/industrial/claims",
        "/api/v1/industrial/datasets",
        "/api/v1/industrial/records",
    ):
        resp = unauth_client.get(path)
        assert resp.status_code == 401, f"Expected 401 on {path}, got {resp.status_code}"


def test_health_and_no_public_signup(unauth_client):
    assert unauth_client.get("/health").status_code == 200
    assert unauth_client.get("/api/v1/industrial/health").status_code == 200
    signup_resp = unauth_client.post(
        "/api/v1/industrial/auth/signup",
        json={"email": "hacker@example.com", "password": "Password123!"},
    )
    assert signup_resp.status_code in (404, 405)


def test_login_all_active_roles_and_bad_password(unauth_client):
    creds = [
        ("admin@lotew.io", "LotewAdmin!2026", "admin", "PLATFORM_INTERNAL"),
        ("yard@metro-porto.example.test", "LotewYard!2026", "yard", "TENANT_SCOPED"),
        ("operator@metro-ops.example.test", "LotewOper!2026", "operator", "TENANT_SCOPED"),
        # Inspector role commented out until client requests it
        # ("inspector@metro-porto.example.test", "LotewInsp!2026", "inspector", "TENANT_SCOPED"),
        ("claims@metro-insurer.example.test", "LotewIns1!2026", "insurer", "TENANT_SCOPED"),
        ("underwriting@iberian-rail.example.test", "LotewIns2!2026", "insurer", "TENANT_SCOPED"),
        ("audit@eurotransit-risk.example.test", "LotewIns3!2026", "insurer", "TENANT_SCOPED"),
    ]
    for email, pwd, expected_role, expected_scope in creds:
        res = unauth_client.post("/api/v1/industrial/auth/login", json={"email": email, "password": pwd})
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["user"]["role"] == expected_role
        assert data["user"]["user_scope"] == expected_scope
        assert data["access_token"]

    bad = unauth_client.post(
        "/api/v1/industrial/auth/login",
        json={"email": "admin@lotew.io", "password": "WrongPassword99"},
    )
    assert bad.status_code == 401


def test_invite_hierarchy_and_accept_invite_flow(unauth_client, auth_headers_for, monkeypatch):
    # Prevent network SMTP call during unit tests while capturing email rendering
    monkeypatch.setattr(
        "app.services.auth_service.send_smtp_email",
        lambda **kwargs: {"delivery_status": "SENT", "delivery_error": None},
    )

    yard_headers = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    op_headers = auth_headers_for(
        role="operator",
        email="operator@metro-ops.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    # Operator cannot invite anyone
    assert (
        unauth_client.post(
            "/api/v1/industrial/auth/invites",
            headers=op_headers,
            json={"email": "newop@metro-porto.example.test", "full_name": "New Op", "role": "operator"},
        ).status_code
        == 403
    )

    # Yard cannot invite admin
    assert (
        unauth_client.post(
            "/api/v1/industrial/auth/invites",
            headers=yard_headers,
            json={"email": "bad@lotew.io", "full_name": "Bad Admin", "role": "admin"},
        ).status_code
        == 403
    )

    # Yard CANNOT invite an insurer (only Lotew Admin creates Insurer accounts)
    yard_ins_res = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=yard_headers,
        json={
            "email": "tenant.insurer@metro-porto.example.test",
            "full_name": "Tenant Scoped Insurer",
            "role": "insurer",
            "insurer_org_id": "INS-METRO-01",
            "insurer_org_name": "Transit Equipment Insurer",
        },
    )
    assert yard_ins_res.status_code == 403

    admin_headers = auth_headers_for()

    # Admin CAN invite an independent Insurer account by email alone (starts with 0 claims until assigned)
    admin_ins_res = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=admin_headers,
        json={
            "email": "independent.insurer@risk-audit.example.test",
            "full_name": "Independent Insurer Account",
            "role": "insurer",
        },
    )
    assert admin_ins_res.status_code == 200, admin_ins_res.text
    assert admin_ins_res.json()["role"] == "insurer"
    new_ins_id = admin_ins_res.json()["insurer_org_id"]
    assert new_ins_id and new_ins_id.startswith("INS-")
    ins_acc = unauth_client.post(
        "/api/v1/industrial/auth/accept-invite",
        json={"token": admin_ins_res.json()["invite_token"], "password": "InsurerStrong!99"},
    )
    assert ins_acc.status_code == 200, ins_acc.text
    indep_ins_headers = {"Authorization": f"Bearer {ins_acc.json()['access_token']}"}
    assert unauth_client.get("/api/v1/industrial/claims", headers=indep_ins_headers).json() == []

    # Admin cannot invite operator or disabled inspector
    assert (
        unauth_client.post(
            "/api/v1/industrial/auth/invites",
            headers=admin_headers,
            json={"email": "direct.op@metro-porto.example.test", "full_name": "Direct Op", "role": "operator", "tenant_id": "metro_porto"},
        ).status_code
        == 403
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/auth/invites",
            headers=admin_headers,
            json={"email": "field.inspector@metro-porto.example.test", "full_name": "Field QA", "role": "inspector", "tenant_id": "metro_porto"},
        ).status_code
        == 400
    )

    # Yard CAN invite an operator for metro_porto
    inv_res = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=yard_headers,
        json={
            "email": "field.operator@metro-porto.example.test",
            "full_name": "Shift Operator Two",
            "role": "operator",
        },
    )
    assert inv_res.status_code == 200, inv_res.text
    inv_data = inv_res.json()
    assert inv_data["tenant_id"] == "metro_porto"
    assert inv_data["delivery_status"] == "SENT"
    assert "Shift Operator Two" in inv_data["email_preview_html"]
    token = inv_data["invite_token"]

    # Preview invite works without auth
    prev_res = unauth_client.get(f"/api/v1/industrial/auth/invites/{token}")
    assert prev_res.status_code == 200
    assert prev_res.json()["role"] == "operator"

    # Accept invite sets password & issues valid Bearer token
    acc_res = unauth_client.post(
        "/api/v1/industrial/auth/accept-invite",
        json={"token": token, "password": "OperatorStrong!99"},
    )
    assert acc_res.status_code == 200, acc_res.text
    assert acc_res.json()["user"]["role"] == "operator"

    # Reusing the same invite token fails
    reuse_res = unauth_client.post(
        "/api/v1/industrial/auth/accept-invite",
        json={"token": token, "password": "AnotherPassword!99"},
    )
    assert reuse_res.status_code == 400


def test_password_reset_flow(unauth_client, monkeypatch):
    monkeypatch.setattr(
        "app.services.auth_service.send_smtp_email",
        lambda **kwargs: {"delivery_status": "SENT", "delivery_error": None},
    )
    req = unauth_client.post(
        "/api/v1/industrial/auth/forgot-password",
        json={"email": "operator@metro-ops.example.test"},
    )
    assert req.status_code == 200
    reset_token = req.json()["reset_token_dev_only"]
    assert reset_token

    conf = unauth_client.post(
        "/api/v1/industrial/auth/reset-password",
        json={"token": reset_token, "new_password": "OperatorUpdated!2026"},
    )
    assert conf.status_code == 200
    assert conf.json()["reset"] is True

    login = unauth_client.post(
        "/api/v1/industrial/auth/login",
        json={"email": "operator@metro-ops.example.test", "password": "OperatorUpdated!2026"},
    )
    assert login.status_code == 200

    # Restore default dev password for other tests
    restore_req = unauth_client.post(
        "/api/v1/industrial/auth/forgot-password",
        json={"email": "operator@metro-ops.example.test"},
    )
    assert restore_req.status_code == 200
    restore_token = restore_req.json()["reset_token_dev_only"]
    restore_conf = unauth_client.post(
        "/api/v1/industrial/auth/reset-password",
        json={"token": restore_token, "new_password": "LotewOper!2026"},
    )
    assert restore_conf.status_code == 200
    assert restore_conf.json()["reset"] is True
    restore_login = unauth_client.post(
        "/api/v1/industrial/auth/login",
        json={"email": "operator@metro-ops.example.test", "password": "LotewOper!2026"},
    )
    assert restore_login.status_code == 200


def test_tenant_users_hide_platform_admins_and_insurers_isolated(unauth_client, auth_headers_for):
    admin_headers = auth_headers_for()
    yard_headers = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    ins1_headers = auth_headers_for(
        role="insurer",
        email="claims@metro-insurer.example.test",
        tenant_id="INS-METRO-01",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-METRO-01",
    )
    ins2_headers = auth_headers_for(
        role="insurer",
        email="underwriting@iberian-rail.example.test",
        tenant_id="INS-IBERIA-02",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-IBERIA-02",
    )

    # Yard user table NEVER contains Lotew Platform Admins, peer Fleet Managers, or Insurer accounts;
    # Yard sees only Fleet Operators within their own tenant
    yard_users = unauth_client.get("/api/v1/industrial/users", headers=yard_headers)
    assert yard_users.status_code == 200
    emails = [u["email"] for u in yard_users.json()]
    roles = {u["role"] for u in yard_users.json()}
    assert "admin@lotew.io" not in emails
    assert "yard" not in roles
    assert "inspector" not in roles
    assert "insurer" not in roles
    assert "operator@metro-ops.example.test" in emails
    assert "claims@metro-insurer.example.test" not in emails

    # Cross-tenant Yard sees no Metro Porto operators
    other_yard = auth_headers_for(
        role="yard",
        email="yard@other-tenant.example.test",
        tenant_id="other_customer_tenant",
        user_scope="TENANT_SCOPED",
    )
    assert unauth_client.get("/api/v1/industrial/users", headers=other_yard).json() == []

    # Platform admin sees all managed tenant/insurer users (yard + operator under scope=tenant)
    admin_tenant_users = unauth_client.get("/api/v1/industrial/users?scope=tenant", headers=admin_headers)
    assert admin_tenant_users.status_code == 200
    admin_tenant_roles = {u["role"] for u in admin_tenant_users.json()}
    assert "inspector" not in admin_tenant_roles
    assert "yard" in admin_tenant_roles
    assert "operator" in admin_tenant_roles

    # Platform admin sees PLATFORM_INTERNAL only under scope=platform
    plat_users = unauth_client.get("/api/v1/industrial/users?scope=platform", headers=admin_headers)
    assert plat_users.status_code == 200
    assert any(u["email"] == "admin@lotew.io" for u in plat_users.json())

    # Insurer 1 sees ONLY claims assigned to INS-METRO-01
    ins1_claims = unauth_client.get("/api/v1/industrial/claims", headers=ins1_headers)
    assert ins1_claims.status_code == 200
    assert len(ins1_claims.json()) >= 1
    assert all(c["assigned_insurer_id"] == "INS-METRO-01" for c in ins1_claims.json())

    # Insurer 2 sees ONLY claims assigned to INS-IBERIA-02 and gets 403 on INS-METRO-01 claim
    ins2_claims = unauth_client.get("/api/v1/industrial/claims", headers=ins2_headers)
    assert ins2_claims.status_code == 200
    assert all(c["assigned_insurer_id"] == "INS-IBERIA-02" for c in ins2_claims.json())

    blocked = unauth_client.get("/api/v1/industrial/claims/CLM-APUTRN01-2020-04/timeline", headers=ins2_headers)
    assert blocked.status_code == 403


def test_role_email_html_formatting():
    out = render_invite_email(
        full_name="Beatriz Costa",
        email="claims@metro-insurer.example.test",
        role="insurer",
        tenant_id="INS-METRO-01",
        insurer_org_name="Transit Equipment Insurer",
        invite_url="http://localhost:5173/accept-invite?token=abc",
    )
    assert "Assigned Insurer Reviewer" in out["subject"]
    assert "Transit Equipment Insurer" in out["html"]
    assert "Accept Invite" in out["html"]


def test_cross_tenant_asset_and_record_isolation(unauth_client, auth_headers_for):
    tenant_b_headers = auth_headers_for(
        role="yard",
        email="fleet@other-tenant.example.test",
        tenant_id="other_customer_tenant",
        user_scope="TENANT_SCOPED",
    )

    assert unauth_client.get("/api/v1/industrial/assets", headers=tenant_b_headers).json() == []
    assert unauth_client.get("/api/v1/industrial/records", headers=tenant_b_headers).json() == []
    assert (
        unauth_client.get("/api/v1/industrial/assets/APU-TRN-01/telemetry", headers=tenant_b_headers).status_code
        == 403
    )
    assert (
        unauth_client.get("/api/v1/industrial/assets/APU-TRN-01/baseline", headers=tenant_b_headers).status_code
        == 403
    )


def test_login_rate_limiting_and_suspended_user(unauth_client, auth_headers_for):
    from app.services.auth_service import get_auth_service

    svc = get_auth_service()
    svc.clear_rate_limits()

    for _ in range(10):
        res = unauth_client.post(
            "/api/v1/industrial/auth/login",
            json={"email": "admin@lotew.io", "password": "BadPassword!"},
        )
        assert res.status_code == 401

    locked = unauth_client.post(
        "/api/v1/industrial/auth/login",
        json={"email": "admin@lotew.io", "password": "LotewAdmin!2026"},
    )
    assert locked.status_code == 429
    svc.clear_rate_limits()

    # Suspended user with existing JWT must be rejected immediately
    svc._users["operator@metro-ops.example.test"]["status"] = "SUSPENDED"
    op_headers = auth_headers_for(
        role="operator",
        email="operator@metro-ops.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    denied = unauth_client.get("/api/v1/industrial/auth/me", headers=op_headers)
    assert denied.status_code == 401
    svc._users["operator@metro-ops.example.test"]["status"] = "ACTIVE"


def test_evidence_and_replay_cross_tenant_and_insurer_scoping(unauth_client, auth_headers_for):
    other_yard = auth_headers_for(
        role="yard",
        email="fleet@other-tenant.example.test",
        tenant_id="other_customer_tenant",
        user_scope="TENANT_SCOPED",
    )
    ins_iberia = auth_headers_for(
        role="insurer",
        email="underwriting@iberian-rail.example.test",
        tenant_id="INS-IBERIA-02",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-IBERIA-02",
    )
    ins_metro = auth_headers_for(
        role="insurer",
        email="claims@metro-insurer.example.test",
        tenant_id="INS-METRO-01",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-METRO-01",
    )

    assert (
        unauth_client.get(
            "/api/v1/industrial/evidence/timeline?tenant_id=metro_porto&asset_id=APU-TRN-01",
            headers=other_yard,
        ).status_code
        == 403
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/evidence/ingest-cycle",
            json={"tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "cycle_id": 1},
            headers=other_yard,
        ).status_code
        == 403
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/replay/evaluate",
            json={"tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "cutoff_cycle": 4, "scenario_id": "SCENARIO_A"},
            headers=other_yard,
        ).status_code
        == 403
    )

    # Assigned insurer INS-IBERIA-02 (May claim) is denied Apr 18 scenario and Apr claim determination
    assert (
        unauth_client.post(
            "/api/v1/industrial/claims/determine",
            json={
                "claim_id": "CLM-APUTRN01-2020-04",
                "decision_id": "DR-A-4-INSP",
                "determination": "UNDER_REVIEW",
                "notes": "Cross-insurer check",
            },
            headers=ins_iberia,
        ).status_code
        == 403
    )

    # Assigned insurer INS-METRO-01 succeeds on CLM-APUTRN01-2020-04 and SCENARIO_A across metro_porto tenant
    det_ok = unauth_client.post(
        "/api/v1/industrial/claims/determine",
        json={
            "claim_id": "CLM-APUTRN01-2020-04",
            "decision_id": "DR-A-4-INSP",
            "determination": "UNDER_REVIEW",
            "notes": "Assigned reviewer check",
            "reviewer_user_id": "spoofed@other.test",
        },
        headers=ins_metro,
    )
    assert det_ok.status_code == 200
    assert det_ok.json()["reviewer_user_id"] == "claims@metro-insurer.example.test"

    metro_replay_ok = unauth_client.post(
        "/api/v1/industrial/replay/evaluate",
        json={"tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "cutoff_cycle": 4, "scenario_id": "SCENARIO_A"},
        headers=ins_metro,
    )
    assert metro_replay_ok.status_code == 200

    # INS-IBERIA-02 gets 403 on SCENARIO_A (Apr) and 200 on SCENARIO_B (May)
    iberia_blocked = unauth_client.post(
        "/api/v1/industrial/replay/evaluate",
        json={"tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "cutoff_cycle": 4, "scenario_id": "SCENARIO_A"},
        headers=ins_iberia,
    )
    assert iberia_blocked.status_code == 403

    iberia_ok = unauth_client.post(
        "/api/v1/industrial/replay/evaluate",
        json={"tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "cutoff_cycle": 4, "scenario_id": "SCENARIO_B"},
        headers=ins_iberia,
    )
    assert iberia_ok.status_code == 200

    # Unassigned insurer org must fail closed (403) on both replay and evidence timeline
    ins_unassigned = auth_headers_for(
        role="insurer",
        email="nobody@unassigned-insurer.example.test",
        tenant_id="INS-UNASSIGNED-99",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-UNASSIGNED-99",
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/replay/evaluate",
            json={"tenant_id": "metro_porto", "asset_id": "APU-TRN-01", "cutoff_cycle": 4, "scenario_id": "SCENARIO_A"},
            headers=ins_unassigned,
        ).status_code
        == 403
    )
    assert (
        unauth_client.get(
            "/api/v1/industrial/evidence/timeline?tenant_id=metro_porto&asset_id=APU-TRN-01",
            headers=ins_unassigned,
        ).status_code
        == 403
    )


def test_verify_signoff_maker_checker_and_demo_fixtures_gate(unauth_client, auth_headers_for, monkeypatch):
    yard_headers = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    admin_headers = auth_headers_for(
        role="admin",
        email="admin@lotew.io",
        tenant_id="lotew_platform",
        user_scope="PLATFORM_INTERNAL",
    )

    # Yard cannot self-sign-off BL-v2 (403 Maker-Checker)
    denied_yard = unauth_client.post(
        "/api/v1/industrial/assets/APU-TRN-01/baseline/verify-signoff",
        json={"asset_id": "APU-TRN-01", "baseline_id": "BL-APU01-v2", "verifier_id": "yard@metro-porto.example.test"},
        headers=yard_headers,
    )
    assert denied_yard.status_code == 403

    # Admin succeeds and backend stamps current_user.email over body verifier_id
    ok_admin = unauth_client.post(
        "/api/v1/industrial/assets/APU-TRN-01/baseline/verify-signoff",
        json={"asset_id": "APU-TRN-01", "baseline_id": "BL-APU01-v2", "verifier_id": "spoofed@yard.test"},
        headers=admin_headers,
    )
    assert ok_admin.status_code == 200
    assert ok_admin.json()["signoff_actor"] == "admin@lotew.io"

    # Sandbox fixture endpoint returns 404 when ENABLE_SANDBOX_CONTROLS is False
    from app.core.config import Settings
    monkeypatch.setattr("app.api.v1.replay.get_settings", lambda: Settings(ENABLE_SANDBOX_CONTROLS=False))
    fixtures_res = unauth_client.get("/api/v1/industrial/replay/demo-fixtures", headers=admin_headers)
    assert fixtures_res.status_code == 404


def test_verify_signoff_reject_via_api_and_cross_tenant_guards(unauth_client, auth_headers_for):
    import io
    import zipfile

    admin_headers = auth_headers_for(
        role="admin",
        email="admin@lotew.io",
        tenant_id="lotew_platform",
        user_scope="PLATFORM_INTERNAL",
    )
    other_yard = auth_headers_for(
        role="yard",
        email="yard@other-tenant.example.test",
        tenant_id="other_customer_tenant",
        user_scope="TENANT_SCOPED",
    )
    ins_metro = auth_headers_for(
        role="insurer",
        email="claims@metro-insurer.example.test",
        tenant_id="INS-METRO-01",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-METRO-01",
    )
    ins_iberia = auth_headers_for(
        role="insurer",
        email="underwriting@iberian-rail.example.test",
        tenant_id="INS-IBERIA-02",
        user_scope="TENANT_SCOPED",
        insurer_org_id="INS-IBERIA-02",
    )

    # 1. Admin can mark BL-v2 REVIEW_REQUIRED with approve=False, then approve=True
    rej = unauth_client.post(
        "/api/v1/industrial/assets/APU-TRN-01/baseline/verify-signoff",
        json={"asset_id": "APU-TRN-01", "baseline_id": "BL-APU01-v2", "approve": False, "notes": "Seal check needed"},
        headers=admin_headers,
    )
    assert rej.status_code == 200
    assert rej.json()["validity_status"] == "REVIEW_REQUIRED"
    assert rej.json()["maturation_stage"] == "STAGE_2_REVIEW_REQUIRED"

    unauth_client.post(
        "/api/v1/industrial/assets/APU-TRN-01/baseline/verify-signoff",
        json={"asset_id": "APU-TRN-01", "baseline_id": "BL-APU01-v2", "approve": True, "notes": "Restored"},
        headers=admin_headers,
    )

    # 2. Cross-tenant yard isolation on users, claims, expiry, alert-action, dossier
    assert (
        unauth_client.patch(
            "/api/v1/industrial/users/3",
            json={"status": "SUSPENDED"},
            headers=other_yard,
        ).status_code
        == 403
    )
    assert unauth_client.delete("/api/v1/industrial/users/3", headers=other_yard).status_code == 403
    assert unauth_client.get("/api/v1/industrial/claims", headers=other_yard).json() == []
    assert (
        unauth_client.get(
            "/api/v1/industrial/operations/expiry-status?asset_id=APU-TRN-01",
            headers=other_yard,
        ).status_code
        == 403
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/operations/alert-action",
            json={"asset_id": "APU-TRN-01", "cycle_id": 4, "action": "RAISE_SERVICE_REQUEST"},
            headers=other_yard,
        ).status_code
        == 403
    )
    assert (
        unauth_client.get("/api/v1/industrial/claims/CLM-APUTRN01-2020-04/dossier", headers=other_yard).status_code
        == 403
    )

    # 3. Insurer trigger_sweep blocked + cross-insurer dossier blocked
    assert (
        unauth_client.get(
            "/api/v1/industrial/operations/expiry-status?asset_id=APU-TRN-01&trigger_sweep=true",
            headers=ins_metro,
        ).status_code
        == 403
    )
    assert (
        unauth_client.get("/api/v1/industrial/claims/CLM-APUTRN01-2020-07/dossier", headers=ins_metro).status_code
        == 403
    )

    # 4. Assigned insurer downloads accurate scenario ZIP without DEMO/SIMULATED text
    dossier_res = unauth_client.get(
        "/api/v1/industrial/claims/CLM-APUTRN01-2020-07/dossier",
        headers=ins_iberia,
    )
    assert dossier_res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dossier_res.content), "r") as zf:
        import json
        rec_data = json.loads(zf.read("decision_record.json").decode("utf-8"))
        summary_txt = zf.read("decision_summary_report.txt").decode("utf-8")
        assert rec_data["scenario_id"] == "SCENARIO_B"
        assert "DEMO" not in summary_txt
        assert "SIMULATED" not in summary_txt
        assert "(Simulated)" not in summary_txt

    # 5. Cross-tenant yard receives 403 on claim timeline and evaluate-claim
    assert (
        unauth_client.get(
            "/api/v1/industrial/claims/CLM-APUTRN01-2020-04/timeline",
            headers=other_yard,
        ).status_code
        == 403
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/replay/evaluate-claim",
            json={
                "claim_id": "CLM-APUTRN01-2020-04",
                "cutoff_time": "2020-04-18T12:00:57Z",
                "proposed_action": "CONTINUE_OPERATION",
            },
            headers=other_yard,
        ).status_code
        == 403
    )


def test_tenant_directory_filtering_and_overview_count(unauth_client, auth_headers_for):
    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")

    # 1. Default unfiltered list preserves backwards compatibility (>= 3 rows)
    raw_res = unauth_client.get("/api/v1/industrial/tenants", headers=admin_hdrs)
    assert raw_res.status_code == 200
    raw_ids = {t["id"] for t in raw_res.json()}
    assert len(raw_ids) >= 3
    assert "metro_porto" in raw_ids

    # 2. customer_only=true excludes insurers, lotew_platform, legacy aliases, and deferred benchmarks
    cust_res = unauth_client.get(
        "/api/v1/industrial/tenants?customer_only=true", headers=admin_hdrs
    )
    assert cust_res.status_code == 200
    cust_ids = {t["id"] for t in cust_res.json()}
    assert "metro_porto" in cust_ids
    for excluded in (
        "INS-METRO-01",
        "INS-IBERIA-02",
        "INS-EURO-03",
        "lotew_platform",
        "metro_insurer",
        "metro_ops",
        "hydraulic_lab",
        "scania_fleet",
        "petrobras_3w",
    ):
        assert excluded not in cust_ids

    # 3. include_deferred=true restores standby benchmark tenants while keeping INS-* / system excluded
    def_res = unauth_client.get(
        "/api/v1/industrial/tenants?customer_only=true&include_deferred=true",
        headers=admin_hdrs,
    )
    assert def_res.status_code == 200
    def_ids = {t["id"] for t in def_res.json()}
    assert "hydraulic_lab" in def_ids
    assert "INS-METRO-01" not in def_ids
    assert "lotew_platform" not in def_ids

    # 4. admin/overview tenants_count aligns with customer_only count
    ov_res = unauth_client.get("/api/v1/industrial/admin/overview", headers=admin_hdrs)
    assert ov_res.status_code == 200
    assert ov_res.json()["tenants_count"] == len(cust_res.json())


def test_update_user_role_and_scope_guardrails(unauth_client, auth_headers_for):
    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")
    yard_hdrs = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    # Yard user cannot reassign operator to another tenant or promote to insurer
    r_cross = unauth_client.patch(
        "/api/v1/industrial/users/3",
        json={"role": "operator", "scope": "INS-METRO-01"},
        headers=yard_hdrs,
    )
    assert r_cross.status_code == 403

    r_promote = unauth_client.patch(
        "/api/v1/industrial/users/3",
        json={"role": "insurer"},
        headers=yard_hdrs,
    )
    assert r_promote.status_code == 403

    # Admin cannot self-demote or self-suspend
    r_self = unauth_client.patch(
        "/api/v1/industrial/users/1",
        json={"role": "yard"},
        headers=admin_hdrs,
    )
    assert r_self.status_code == 400
    r_suspend = unauth_client.patch(
        "/api/v1/industrial/users/1",
        json={"status": "SUSPENDED"},
        headers=admin_hdrs,
    )
    assert r_suspend.status_code == 400

    # Yard user sees ONLY tenant operators (not self, admin, yard, inspector, or insurer) and cannot delete own active account
    yard_users = unauth_client.get("/api/v1/industrial/users", headers=yard_hdrs).json()
    assert all(u["role"] == "operator" for u in yard_users)
    r_self_del = unauth_client.delete(
        "/api/v1/industrial/users/2",
        headers=yard_hdrs,
    )
    assert r_self_del.status_code == 400


def test_linked_outcome_persists_to_canonical_outcomes_without_mutating_digest(
    unauth_client, auth_headers_for, monkeypatch
):
    from app.services.supabase_store import get_supabase_workspace_client

    sb = get_supabase_workspace_client()
    canonical_calls = []
    monkeypatch.setattr(sb, "insert_linked_event", lambda **kwargs: True)
    monkeypatch.setattr(
        sb,
        "insert_canonical_outcome",
        lambda **kwargs: canonical_calls.append(kwargs) or True,
    )

    op_hdrs = auth_headers_for(
        role="operator",
        email="operator@metro-ops.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    recs = unauth_client.get("/api/v1/industrial/records", headers=op_hdrs)
    assert recs.status_code == 200
    target = recs.json()[0]
    rec_id = target["record_id"]
    orig_sha = target["canonical_data_sha256"]

    # 1. EXECUTION_CONFIRMED updates linked_events only (not outcomes.canonical_outcomes)
    r_exec = unauth_client.post(
        f"/api/v1/industrial/records/{rec_id}/outcomes",
        json={
            "event_type": "EXECUTION_CONFIRMED",
            "detail": "Service visit confirmed by technician",
            "recorded_by": "operator@metro-ops.example.test",
        },
        headers=op_hdrs,
    )
    assert r_exec.status_code == 200
    assert r_exec.json()["canonical_data_sha256"] == orig_sha
    assert len(canonical_calls) == 0

    # 2. Ambiguous non-conclusion outcome -> is_failure=False in outcomes.canonical_outcomes
    r_neutral = unauth_client.post(
        f"/api/v1/industrial/records/{rec_id}/outcomes",
        json={
            "event_type": "OUTCOME_OBSERVED",
            "detail": "Service visit completed. No conclusion is drawn about whether a failure was prevented.",
            "recorded_by": "operator@metro-ops.example.test",
        },
        headers=op_hdrs,
    )
    assert r_neutral.status_code == 200
    assert r_neutral.json()["canonical_data_sha256"] == orig_sha
    assert len(canonical_calls) == 1
    assert canonical_calls[0]["is_failure"] is False
    assert canonical_calls[0]["ground_truth_score"] == 0.0

    # 3. Confirmed physical failure -> is_failure=True in outcomes.canonical_outcomes
    r_fail = unauth_client.post(
        f"/api/v1/industrial/records/{rec_id}/outcomes",
        json={
            "event_type": "OUTCOME_OBSERVED",
            "detail": "Air dryer valve leak confirmed during workshop inspection.",
            "recorded_by": "operator@metro-ops.example.test",
        },
        headers=op_hdrs,
    )
    assert r_fail.status_code == 200
    assert r_fail.json()["canonical_data_sha256"] == orig_sha
    assert len(canonical_calls) == 2
    assert canonical_calls[1]["is_failure"] is True
    assert canonical_calls[1]["ground_truth_score"] == 1.0
    assert canonical_calls[1]["tenant_id"] == target["tenant_id"]


def test_create_tenant_with_yard_manager_invite(unauth_client, auth_headers_for, monkeypatch):
    monkeypatch.setattr(
        "app.services.auth_service.send_smtp_email",
        lambda **kwargs: {"delivery_status": "SENT", "delivery_error": None},
    )
    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")
    res = unauth_client.post(
        "/api/v1/industrial/tenants",
        headers=admin_hdrs,
        json={
            "name": "Nordic Rail Fleet",
            "industry": "Rail Pneumatic Fleet",
            "access": "Active",
            "manager_name": "Soren Lindqvist",
            "manager_email": "soren@nordic-rail.example.test",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["name"] == "Nordic Rail Fleet"
    assert body["industry"] == "Rail Pneumatic Fleet"
    assert "manager_invite" in body
    assert body["manager_invite"]["role"] == "yard"
    assert body["manager_invite"]["tenant_id"] == body["id"]
    assert body["manager_invite"]["email"] == "soren@nordic-rail.example.test"


def test_admin_crud_restricted_from_operators_and_disabled_inspector(unauth_client, auth_headers_for):
    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")
    yard_hdrs = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    # Admin does NOT create Fleet Operators or disabled Inspector directly
    assert (
        unauth_client.post(
            "/api/v1/industrial/users",
            headers=admin_hdrs,
            json={"name": "Bad Op", "email": "badop@metro.test", "role": "operator", "scope": "metro_porto"},
        ).status_code
        == 403
    )
    assert (
        unauth_client.post(
            "/api/v1/industrial/users",
            headers=admin_hdrs,
            json={"name": "Disabled Insp", "email": "badinsp@metro.test", "role": "inspector", "scope": "metro_porto"},
        ).status_code
        == 403
    )

    # Admin CAN manage existing operator user (suspend / deactivate / reactivate), and CAN edit yard manager
    op_deact = unauth_client.patch(
        "/api/v1/industrial/users/3",
        headers=admin_hdrs,
        json={"status": "DEACTIVATED"},
    )
    assert op_deact.status_code == 200
    assert op_deact.json()["status"] == "DEACTIVATED"

    # Deactivated operator JWT & login are rejected immediately
    op_hdrs = auth_headers_for(
        role="operator",
        email="operator@metro-ops.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    assert unauth_client.get("/api/v1/industrial/assets", headers=op_hdrs).status_code == 401
    assert (
        unauth_client.post(
            "/api/v1/industrial/auth/login",
            json={"email": "operator@metro-ops.example.test", "password": "LotewOper!2026"},
        ).status_code
        == 401
    )

    # Restore operator to ACTIVE for downstream tests
    op_react = unauth_client.patch(
        "/api/v1/industrial/users/3",
        headers=admin_hdrs,
        json={"status": "ACTIVE"},
    )
    assert op_react.status_code == 200
    assert op_react.json()["status"] == "ACTIVE"

    # Admin CAN edit a Tenant Fleet Manager (yard, id=2)
    yard_patch = unauth_client.patch(
        "/api/v1/industrial/users/2",
        headers=admin_hdrs,
        json={"status": "ACTIVE"},
    )
    assert yard_patch.status_code == 200
    assert yard_patch.json()["role"] == "yard"

    # Asset creation (POST /assets) is Admin-only (Yard receives 403)
    assert (
        unauth_client.post(
            "/api/v1/industrial/assets",
            headers=yard_hdrs,
            json={"asset_id": "APU-YARD-NOPE", "tenant_name": "metro_porto", "components": ["Compressor"]},
        ).status_code
        == 403
    )


def test_operator_asset_assignments_quality_gate_immutability_and_record_preservation(
    unauth_client, auth_headers_for, monkeypatch
):
    from app.api.v1.replay import get_pipeline_service
    from app.models.authority import ActionEvaluationRequest, CausalObservationInput, ChannelReading, ProposedActionType
    from datetime import datetime, timedelta, timezone

    monkeypatch.setattr(
        "app.services.auth_service.send_smtp_email",
        lambda **kwargs: {"delivery_status": "SENT", "delivery_error": None},
    )
    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")
    yard_hdrs = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    op_hdrs = auth_headers_for(
        role="operator",
        email="operator@metro-ops.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    # 1. Option A defaults: operator sees only APU-TRN-01 & APU-TRN-02, gets 403 on unassigned APU-TRN-03
    op_assets = unauth_client.get("/api/v1/industrial/assets", headers=op_hdrs)
    assert op_assets.status_code == 200
    op_asset_ids = {a["asset_id"] for a in op_assets.json()}
    assert {"APU-TRN-01", "APU-TRN-02"}.issubset(op_asset_ids)
    assert "APU-TRN-03" not in op_asset_ids
    assert unauth_client.get("/api/v1/industrial/assets/APU-TRN-03/telemetry", headers=op_hdrs).status_code == 403
    assert unauth_client.get("/api/v1/industrial/assets/APU-TRN-03/baseline", headers=op_hdrs).status_code == 403
    assert (
        unauth_client.post(
            "/api/v1/industrial/evidence/submit-observation",
            headers=op_hdrs,
            data={"tenant_id": "metro_porto", "asset_id": "APU-TRN-03", "submission_type": "OBSERVATION", "notes": "Blocked"},
        ).status_code
        == 403
    )

    # 2. Yard retrieves available insurer accounts for claim assignment & assigns APU-TRN-03 temporarily
    ins_accts = unauth_client.get("/api/v1/industrial/insurers/accounts", headers=yard_hdrs)
    assert ins_accts.status_code == 200
    assert any(a["insurer_org_id"] == "INS-METRO-01" for a in ins_accts.json())

    assign_res = unauth_client.put(
        "/api/v1/industrial/assets/APU-TRN-03/assignments",
        headers=yard_hdrs,
        json={"operator_emails": ["operator@metro-ops.example.test"]},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["operator_emails"] == ["operator@metro-ops.example.test"]
    assert unauth_client.get("/api/v1/industrial/assets/APU-TRN-03/telemetry", headers=op_hdrs).status_code == 200

    # Restore APU-TRN-03 to unassigned
    assert (
        unauth_client.put(
            "/api/v1/industrial/assets/APU-TRN-03/assignments",
            headers=yard_hdrs,
            json={"operator_emails": []},
        ).status_code
        == 200
    )

    # 3. Operator field submissions go through Quality Gate validation (ACCEPTED vs REJECTED_CORRUPT)
    valid_obs = unauth_client.post(
        "/api/v1/industrial/evidence/submit-observation",
        headers=op_hdrs,
        data={
            "tenant_id": "metro_porto",
            "asset_id": "APU-TRN-01",
            "submission_type": "SERVICE_RECORD",
            "notes": "Inspected dryer tower drain valve on site.",
            "reading_channel": "TP2",
            "reading_value": "9.12",
            "reading_unit": "bar",
        },
    )
    assert valid_obs.status_code == 200, valid_obs.text
    assert valid_obs.json()["validation_status"] == "ACCEPTED"
    assert len(valid_obs.json()["raw_file_sha256"]) == 64

    bad_obs = unauth_client.post(
        "/api/v1/industrial/evidence/submit-observation",
        headers=op_hdrs,
        data={
            "tenant_id": "metro_porto",
            "asset_id": "APU-TRN-01",
            "submission_type": "READING",
            "notes": "Corrupt PLC reading",
            "reading_channel": "TP2",
            "reading_value": "-999.0",
            "reading_unit": "bar",
        },
    )
    assert bad_obs.status_code == 200, bad_obs.text
    assert bad_obs.json()["validation_status"] == "REJECTED_CORRUPT"

    # 4. Hard immutability guard: cannot overwrite an existing sealed decision record
    pipeline = get_pipeline_service()
    existing_rec_id = next(iter(pipeline.sealed_records.keys()))
    existing_sha = pipeline.sealed_records[existing_rec_id].canonical_data_sha256
    t_now = datetime(2020, 4, 18, 12, 0, tzinfo=timezone.utc)
    req = ActionEvaluationRequest(
        tenant_id="metro_porto",
        asset_id="APU-TRN-01",
        profile_id="metropt3_air_compressor",
        proposed_action=ProposedActionType.CONTINUE_OPERATION,
        cutoff_time=t_now + timedelta(seconds=10),
        observations=[
            CausalObservationInput(
                tenant_id="metro_porto",
                asset_id="APU-TRN-01",
                cycle_id=1,
                documented_time=t_now,
                event_time=t_now,
                ingestion_time=t_now + timedelta(seconds=2),
                available_time=t_now + timedelta(seconds=4),
                channels=[ChannelReading(channel="TP2", value=9.1, unit="bar", provenance_group="APU_PLC_GATEWAY")],
            )
        ],
    )
    with pytest.raises(ValueError, match="immutable"):
        pipeline.evaluate_and_seal(req, record_id=existing_rec_id)

    # 5. Deleting a temporary user never removes historical decision records
    temp_user = unauth_client.post(
        "/api/v1/industrial/users",
        headers=yard_hdrs,
        json={"name": "Temp Op", "email": "tempop@metro-porto.example.test", "role": "operator", "scope": "metro_porto"},
    )
    assert temp_user.status_code == 200
    temp_id = temp_user.json()["id"]
    assert unauth_client.delete(f"/api/v1/industrial/users/{temp_id}", headers=admin_hdrs).status_code == 200
    preserved = unauth_client.get(f"/api/v1/industrial/records/{existing_rec_id}", headers=admin_hdrs)
    assert preserved.status_code == 200
    assert preserved.json()["canonical_data_sha256"] == existing_sha


def test_create_invite_rejects_duplicate_existing_email(unauth_client, auth_headers_for):
    admin_hdrs = auth_headers_for(
        role="admin",
        email="admin@lotew.io",
        tenant_id="lotew_platform",
        user_scope="PLATFORM_INTERNAL",
    )
    res = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=admin_hdrs,
        json={
            "email": "yard@metro-porto.example.test",
            "full_name": "Duplicate Yard",
            "role": "yard",
            "tenant_id": "metro_porto",
        },
    )
    assert res.status_code == 409
    assert "already exists" in res.json()["detail"].lower()


def test_create_claim_incident_date_validation(unauth_client, auth_headers_for):
    yard_hdrs = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    future_start = unauth_client.post(
        "/api/v1/industrial/claims",
        headers=yard_hdrs,
        json={
            "asset_id": "APU-TRN-01",
            "component_name": "Dryer Valve",
            "amount_demo_usd": 1200,
            "incident_start_time": "2027-01-10T00:00:00Z",
            "incident_end_time": "2027-01-10T12:00:00Z",
            "assigned_insurer_id": "INS-METRO-01",
        },
    )
    assert future_start.status_code == 400
    assert "future" in future_start.json()["detail"].lower()

    future_end = unauth_client.post(
        "/api/v1/industrial/claims",
        headers=yard_hdrs,
        json={
            "asset_id": "APU-TRN-01",
            "component_name": "Dryer Valve",
            "amount_demo_usd": 1200,
            "incident_start_time": "2020-04-18T00:00:00Z",
            "incident_end_time": "2027-05-01T00:00:00Z",
            "assigned_insurer_id": "INS-METRO-01",
        },
    )
    assert future_end.status_code == 400
    assert "future" in future_end.json()["detail"].lower()

    end_before_start = unauth_client.post(
        "/api/v1/industrial/claims",
        headers=yard_hdrs,
        json={
            "asset_id": "APU-TRN-01",
            "component_name": "Dryer Valve",
            "amount_demo_usd": 1200,
            "incident_start_time": "2020-04-18T12:00:00Z",
            "incident_end_time": "2020-04-17T12:00:00Z",
            "assigned_insurer_id": "INS-METRO-01",
        },
    )
    assert end_before_start.status_code == 400
    assert "earlier than incident start" in end_before_start.json()["detail"].lower()

    valid_res = unauth_client.post(
        "/api/v1/industrial/claims",
        headers=yard_hdrs,
        json={
            "asset_id": "APU-TRN-01",
            "component_name": "Dryer Valve",
            "amount_demo_usd": 1200,
            "incident_start_time": "2020-04-18T00:00:00Z",
            "incident_end_time": "2020-04-18T23:59:59Z",
            "assigned_insurer_id": "INS-METRO-01",
        },
    )
    assert valid_res.status_code == 200
    assert valid_res.json()["incident_start_time"].startswith("2020-04-18T00:00:00")
    assert valid_res.json()["incident_end_time"].startswith("2020-04-18T23:59:59")


def test_security_audit_hardening_all_verified_fixes(unauth_client, auth_headers_for, monkeypatch):
    from app.api.v1.workspace import _is_yard_visible_user, get_workspace_store
    from app.services.auth_service import get_auth_service

    monkeypatch.setattr(
        "app.services.auth_service.send_smtp_email",
        lambda **kwargs: {"delivery_status": "SENT", "delivery_error": None},
    )

    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")
    yard_hdrs = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )
    op_hdrs = auth_headers_for(
        role="operator",
        email="operator@metro-ops.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    # #1: Forgot password must NOT send tokens or reactivate SUSPENDED / PENDING users
    pend_inv = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=yard_hdrs,
        json={"email": "pending.op@metro-porto.example.test", "full_name": "Pending Op", "role": "operator"},
    )
    assert pend_inv.status_code == 200, pend_inv.text
    rst_pend = unauth_client.post(
        "/api/v1/industrial/auth/forgot-password",
        json={"email": "pending.op@metro-porto.example.test"},
    )
    assert rst_pend.status_code == 200
    assert rst_pend.json().get("reset_token_dev_only") is None

    # #4: Cross-tenant PENDING invite hijack returns 409
    other_yard_hdrs = auth_headers_for(
        role="yard",
        email="other@other-yard.example.test",
        tenant_id="other_tenant_x",
        user_scope="TENANT_SCOPED",
    )
    hijack = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=other_yard_hdrs,
        json={"email": "pending.op@metro-porto.example.test", "full_name": "Hijacked Op", "role": "operator"},
    )
    assert hijack.status_code == 409

    # #5 (Option 1): POST /claims/determine allows admin+insurer ONLY (yard -> 403), and unassigned insurer -> 403
    assert (
        unauth_client.post(
            "/api/v1/industrial/claims/determine",
            headers=yard_hdrs,
            json={"claim_id": "CLM-APUTRN01-2020-04", "decision_id": "DR-1", "determination": "APPROVED", "notes": "Yard attempt"},
        ).status_code
        == 403
    )

    # #6: POST /claims blocks cross-tenant asset_id for yard and uses asset tenant for admin
    store = get_workspace_store()
    store.tenants.append({"id": "ten_b_audit", "name": "Tenant B Audit", "industry": "Energy", "access": "Active"})
    store.assets.append({
        "asset_id": "COMP-B-01",
        "tenant_id": "ten_b_audit",
        "tenant": "Tenant B Audit",
        "type": "Compressor",
        "profile_id": "metropt3_air_compressor",
        "components": ["Air Compressor"],
        "status": "Active",
    })
    cross_claim = unauth_client.post(
        "/api/v1/industrial/claims",
        headers=yard_hdrs,
        json={
            "asset_id": "COMP-B-01",
            "component_name": "Dryer Valve",
            "amount_demo_usd": 1000,
            "incident_start_time": "2025-05-01T00:00:00Z",
            "incident_end_time": "2025-05-01T06:00:00Z",
            "assigned_insurer_id": "INS-METRO-01",
        },
    )
    assert cross_claim.status_code == 403

    admin_claim = unauth_client.post(
        "/api/v1/industrial/claims",
        headers=admin_hdrs,
        json={
            "asset_id": "COMP-B-01",
            "component_name": "Dryer Valve",
            "amount_demo_usd": 1500,
            "incident_start_time": "2025-05-01T00:00:00Z",
            "incident_end_time": "2025-05-01T06:00:00Z",
            "assigned_insurer_id": "INS-METRO-01",
        },
    )
    assert admin_claim.status_code == 200, admin_claim.text
    assert admin_claim.json()["tenant_id"] == "ten_b_audit"

    # #20: Out-of-dataset 2025 claim with no DB telemetry returns empty frames (no APR_18 fallback)
    tl_empty = unauth_client.get(f"/api/v1/industrial/claims/{admin_claim.json()['claim_id']}/timeline", headers=admin_hdrs)
    assert tl_empty.status_code == 200
    assert tl_empty.json()["frames"] == []

    # #9: POST /tenants with duplicate manager email fails with 409 WITHOUT leaving orphan tenant
    tenants_before = len(store.tenants)
    dup_tenant = unauth_client.post(
        "/api/v1/industrial/tenants",
        headers=admin_hdrs,
        json={
            "name": "Orphan Check Tenant",
            "industry": "Logistics",
            "manager_name": "Existing Yard",
            "manager_email": "yard@metro-porto.example.test",
        },
    )
    assert dup_tenant.status_code == 409
    assert len(store.tenants) == tenants_before

    # #11 & #8 & #2 & #3: Assigning non-ACTIVE operator rejected; deleting user invalidates JWT & cleans assignments
    assert (
        unauth_client.put(
            "/api/v1/industrial/assets/APU-TRN-03/assignments",
            headers=yard_hdrs,
            json={"operator_emails": ["pending.op@metro-porto.example.test"]},
        ).status_code
        == 400
    )
    acc_op = unauth_client.post(
        "/api/v1/industrial/auth/accept-invite",
        json={"token": pend_inv.json()["invite_token"], "password": "PendingOp!2026"},
    )
    assert acc_op.status_code == 200
    op_tok_hdrs = {"Authorization": f"Bearer {acc_op.json()['access_token']}"}

    assert (
        unauth_client.put(
            "/api/v1/industrial/assets/APU-TRN-03/assignments",
            headers=yard_hdrs,
            json={"operator_emails": ["pending.op@metro-porto.example.test"]},
        ).status_code
        == 200
    )

    # Create user record via POST /users (#18 duplicate check + #2 delete + #11 cleanup)
    dup_u = unauth_client.post(
        "/api/v1/industrial/users",
        headers=yard_hdrs,
        json={"name": "Dup", "email": "operator@metro-ops.example.test", "role": "operator", "scope": "metro_porto"},
    )
    assert dup_u.status_code == 409

    # #8: Direct PENDING -> ACTIVE via PATCH /users/{id} blocked with 400; tenant sync propagates to invite preview
    pend_sync_inv = unauth_client.post(
        "/api/v1/industrial/auth/invites",
        headers=yard_hdrs,
        json={"email": "pendingsync.op@metro-porto.example.test", "full_name": "Pending Sync Op", "role": "operator"},
    )
    assert pend_sync_inv.status_code == 200
    pend_users = unauth_client.get("/api/v1/industrial/users", headers=admin_hdrs).json()
    pend_row = next(u for u in pend_users if u["email"] == "pendingsync.op@metro-porto.example.test")
    assert pend_row["status"].upper() == "PENDING"
    assert (
        unauth_client.patch(
            f"/api/v1/industrial/users/{pend_row['id']}",
            headers=admin_hdrs,
            json={"status": "ACTIVE"},
        ).status_code
        == 400
    )
    # Updating role/tenant while PENDING keeps user_invites in sync (#8)
    store.tenants.append({"id": "ten_sync_dest", "name": "Tenant Sync Dest", "industry": "Energy", "access": "Active"})
    assert (
        unauth_client.patch(
            f"/api/v1/industrial/users/{pend_row['id']}",
            headers=admin_hdrs,
            json={"scope": "ten_sync_dest"},
        ).status_code
        == 200
    )
    prev_after = unauth_client.get(f"/api/v1/industrial/auth/invites/{pend_sync_inv.json()['invite_token']}")
    assert prev_after.status_code == 200
    assert prev_after.json()["tenant_id"] == "ten_sync_dest"

    # #3: Admin updates active user tenant -> active JWT immediately sees updated tenant on /auth/me
    store.tenants.append({"id": "ten_c_sync", "name": "Tenant C Sync", "industry": "Energy", "access": "Active"})
    created_temp = unauth_client.post(
        "/api/v1/industrial/users",
        headers=yard_hdrs,
        json={"name": "Delete Me Op", "email": "deleteme.op@metro-porto.example.test", "role": "operator", "scope": "metro_porto"},
    )
    assert created_temp.status_code == 200
    del_uid = created_temp.json()["id"]
    get_auth_service()._users["deleteme.op@metro-porto.example.test"] = {
        "id": "del-1",
        "user_id": "deleteme.op@metro-porto.example.test",
        "email": "deleteme.op@metro-porto.example.test",
        "full_name": "Delete Me Op",
        "role": "operator",
        "tenant_id": "metro_porto",
        "user_scope": "TENANT_SCOPED",
        "status": "ACTIVE",
    }
    del_tok = get_auth_service().create_access_token(
        get_auth_service().decode_access_token(acc_op.json()["access_token"]).model_copy(
            update={"email": "deleteme.op@metro-porto.example.test", "user_id": "deleteme.op@metro-porto.example.test"}
        )
    )
    del_hdrs = {"Authorization": f"Bearer {del_tok}"}
    assert unauth_client.patch(f"/api/v1/industrial/users/{del_uid}", headers=admin_hdrs, json={"scope": "ten_c_sync"}).status_code == 200
    me_refreshed = unauth_client.get("/api/v1/industrial/auth/me", headers=del_hdrs)
    assert me_refreshed.status_code == 200
    assert me_refreshed.json()["tenant_id"] == "ten_c_sync"
    # Restore tenant_id to metro_porto before assigning to APU-TRN-04
    assert unauth_client.patch(f"/api/v1/industrial/users/{del_uid}", headers=admin_hdrs, json={"scope": "metro_porto"}).status_code == 200
    assert unauth_client.get("/api/v1/industrial/assets", headers=del_hdrs).status_code == 200

    assert (
        unauth_client.put(
            "/api/v1/industrial/assets/APU-TRN-04/assignments",
            headers=yard_hdrs,
            json={"operator_emails": ["deleteme.op@metro-porto.example.test"]},
        ).status_code
        == 200
    )
    assert unauth_client.delete(f"/api/v1/industrial/users/{del_uid}", headers=admin_hdrs).status_code == 200
    # Active JWT for deleted user is immediately 401 (#2) and assignment cleared (#11)
    assert unauth_client.get("/api/v1/industrial/assets", headers=del_hdrs).status_code == 401
    assign_after = unauth_client.get("/api/v1/industrial/assets/APU-TRN-04/assignments", headers=yard_hdrs)
    assert "deleteme.op@metro-porto.example.test" not in assign_after.json()["operator_emails"]

    # #12: Operator cannot access claims/timeline/dossier for unassigned assets
    store.claims.append({
        "claim_id": "CLM-UNASSIGNED-03",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-03",
        "rental_party": "Metro do Porto",
        "component": "Air Compressor",
        "amount_demo_usd": 5000,
        "status": "Submitted",
        "incident_start_time": "2020-04-18T00:00:00Z",
        "incident_end_time": "2020-04-18T23:59:59Z",
        "lead_in_hours": 24,
        "assigned_insurer_id": "INS-METRO-01",
    })
    op_claims = unauth_client.get("/api/v1/industrial/claims", headers=op_hdrs).json()
    assert all(c["asset_id"] != "APU-TRN-03" for c in op_claims)
    assert unauth_client.get("/api/v1/industrial/claims/CLM-UNASSIGNED-03/timeline", headers=op_hdrs).status_code == 403
    assert unauth_client.get("/api/v1/industrial/claims/CLM-UNASSIGNED-03/dossier", headers=op_hdrs).status_code == 403

    # #13: Blank tenant_id user is NOT visible to yard manager
    assert _is_yard_visible_user({"role": "operator", "user_scope": "TENANT_SCOPED", "tenant_id": ""}, "metro_porto") is False

    # #14: baseline?version=v2 on APU-TRN-02 does NOT leak APU-TRN-01's BL-APU01-v2
    assert unauth_client.get("/api/v1/industrial/assets/APU-TRN-02/baseline?version=v2", headers=yard_hdrs).status_code == 404

    # #17: submit-observation defaults tenant_id to current_user.tenant_id
    obs_res = unauth_client.post(
        "/api/v1/industrial/evidence/submit-observation",
        headers=op_tok_hdrs,
        data={"asset_id": "APU-TRN-03", "submission_type": "OBSERVATION", "notes": "Nominal inspection."},
    )
    assert obs_res.status_code == 200, obs_res.text
    assert obs_res.json()["tenant_id"] == "metro_porto"


def test_asset_auto_id_uniqueness_and_append_only_components(unauth_client, auth_headers_for):
    admin_hdrs = auth_headers_for(role="admin", email="admin@lotew.io")
    yard_hdrs = auth_headers_for(
        role="yard",
        email="yard@metro-porto.example.test",
        tenant_id="metro_porto",
        user_scope="TENANT_SCOPED",
    )

    # 1. Creating an asset with asset_name (and no asset_id) generates a unique backend asset_id
    r1 = unauth_client.post(
        "/api/v1/industrial/assets",
        headers=admin_hdrs,
        json={
            "asset_name": "Auxiliary Compressor Unit 5",
            "tenant_name": "Metro do Porto — Fleet Engineering",
            "asset_type": "Rotary Screw Air Compressor (APU)",
            "components": ["Air Compressor", "Oil Cooler"],
        },
    )
    assert r1.status_code == 200, r1.text
    a1 = r1.json()
    assert a1["asset_id"].startswith("AST-")
    assert a1["asset_name"] == "Auxiliary Compressor Unit 5"
    assert a1["components"] == ["Air Compressor", "Oil Cooler"]

    # 2. Creating another asset with the exact same asset_name still generates a distinct asset_id
    r2 = unauth_client.post(
        "/api/v1/industrial/assets",
        headers=admin_hdrs,
        json={
            "asset_name": "Auxiliary Compressor Unit 5",
            "tenant_name": "Metro do Porto — Fleet Engineering",
            "asset_type": "Rotary Screw Air Compressor (APU)",
            "components": ["Dryer Tower"],
        },
    )
    assert r2.status_code == 200, r2.text
    a2 = r2.json()
    assert a2["asset_id"] != a1["asset_id"]

    # 3. Direct API duplicate asset_id is rejected with 409 Conflict (no overwrite)
    r_dup = unauth_client.post(
        "/api/v1/industrial/assets",
        headers=admin_hdrs,
        json={
            "asset_id": a1["asset_id"],
            "asset_name": "Should Not Overwrite",
            "tenant_name": "Metro do Porto — Fleet Engineering",
            "components": ["Valve"],
        },
    )
    assert r_dup.status_code == 409

    # 4. Append-only component additions: non-admin receives 403; admin appends without removing existing
    assert (
        unauth_client.post(
            f"/api/v1/industrial/assets/{a1['asset_id']}/components",
            headers=yard_hdrs,
            json={"components": ["Pressure Relief Valve"]},
        ).status_code
        == 403
    )

    r_app = unauth_client.post(
        f"/api/v1/industrial/assets/{a1['asset_id']}/components",
        headers=admin_hdrs,
        json={"components": ["oil cooler", "Pressure Relief Valve", "LPS Switch"]},
    )
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["components"] == [
        "Air Compressor",
        "Oil Cooler",
        "Pressure Relief Valve",
        "LPS Switch",
    ]

    # Duplicate-only or blank component submission returns 400
    assert (
        unauth_client.post(
            f"/api/v1/industrial/assets/{a1['asset_id']}/components",
            headers=admin_hdrs,
            json={"components": ["Pressure Relief Valve"]},
        ).status_code
        == 400
    )
