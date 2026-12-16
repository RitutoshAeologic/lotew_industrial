# Lotew Industrial — QA Verification Report (MetroPT-3 & Invite-Only Governance)

**Branch:** `fix/metropt3-verification`  
**Repository:** `/Users/ritutosh/StudioProjects/lotew_industrial`  
**Date:** 2026-12-15  
**Scope:** End-to-end verification of the 4 active RBAC roles (plus disabled `inspector` guardrail), Day 1 MetroPT-3 Stage 1–8 JSON contracts, Day 2 Postman collection, UI refinements, responsive layout (`<= 620px`), and automated frontend/backend test suites.

---

## 1. Executive Summary

All automated verification suites for the backend and frontend passed on the latest run without modifying core application behavior during Day 2 QA:

| Check | Command | Latest Result |
|---|---|---|
| **Postman Collection JSON** | `python3 -m json.tool docs/lotew_industrial.postman_collection.json > /dev/null` | **PASS** (valid Postman v2.1.0 JSON, 6 folders) |
| **Backend RBAC & Stage Contracts** | `SUPABASE_URL="" python3 -m pytest tests/test_auth_and_rbac.py tests/test_stage_json_contracts.py -v --tb=short` | **22 passed, 1 warning** in 1.68s |
| **Frontend Lint** | `npm run lint` (`eslint src --ext ts,tsx --max-warnings 0`) | **PASS** (0 errors, 0 warnings) |
| **Frontend Unit & UI Tests** | `npm test` (`vitest run`) | **7 files, 20 tests passed** (includes 4 new tests in `src/test/uiRefinements.test.tsx`) |
| **Frontend Typecheck & Build** | `npm run build` (`tsc -b && vite build`) | **PASS** (`169 modules transformed`, built in 633ms) |

---

## 2. Role-Based Access Control (RBAC) Audit

### 2.1 Active Roles (4)

1. **`admin` (`Platform Admin`, scope `PLATFORM_WIDE`, tenant `lotew_platform`)**
   - Full platform governance: tenant directory (`/api/v1/tenants`), customer-only filtering, user management (`/api/v1/users`), fleet manager invitations (`/api/v1/auth/invites`), dataset onboarding (`/api/v1/datasets`), and action standards (`/api/v1/standards`).
   - Verified via `test_tenant_directory_filtering_and_overview_count`, `test_create_tenant_with_yard_manager_invite`, and `test_update_user_role_and_scope_guardrails`.

2. **`yard` (`Fleet Manager`, scope `TENANT_SCOPED`, e.g., `metro_porto`)**
   - Manages tenant assets, commissioning baselines, damage claims, and tenant team invites (`operator` and `insurer` only).
   - Cannot access platform-wide `/tenants` creation, cannot view platform admins, and cannot mutate insurers outside its assigned claims/org guardrails.
   - `TopBar` displays the `FLEET MANAGER` role badge (`TopBar.tsx`) instead of raw `yard`.

3. **`operator` (`Control Room Operator`, scope `TENANT_SCOPED`, e.g., `metro_porto`)**
   - Live telemetry monitoring, MetroPT-3 decision evaluation (`/api/v1/authority/evaluate`), expiry checks (`/api/v1/authority/expiry-status`), and linked operational outcomes (`/api/v1/authority/outcomes`).
   - Blocked (`403`) from admin CRUD endpoints (`test_admin_crud_restricted_from_operators_and_disabled_inspector`).

4. **`insurer` (`Assigned Insurer`, scope `TENANT_SCOPED`, org-scoped e.g., `INS-METRO-01`, `INS-IBERIA-02`, `INS-EURO-03`)**
   - Restricted to claims assigned to their insurer organization / reviewer email (`_insurer_can_access_claim`).
   - Read/replay/verify access on assigned claim evidence (`/api/v1/replay`, `/api/v1/evidence`) and maker-checker sign-off (`/api/v1/authority/verify`).
   - Cross-tenant and unassigned claim access returns `403` (`test_evidence_and_replay_cross_tenant_and_insurer_scoping`, `test_verify_signoff_reject_via_api_and_cross_tenant_guards`).

### 2.2 Disabled Role Guardrail (`inspector`)

- `inspector` remains intentionally disabled following commit `c260ce1` (`403` on login, `/inspector/*` routes commented out in `routes.tsx`).
- Verified in `test_admin_crud_restricted_from_operators_and_disabled_inspector` and included in Folder 6 of `docs/lotew_industrial.postman_collection.json`.

---

## 3. UI Refinements & Responsive Layout (`<= 620px`)

Verified via `frontend/src/test/uiRefinements.test.tsx` and direct inspection of `frontend/src/core/theme/appTheme.css`:

1. **Toast Deduplication (`useUiStore`):**
   - Identical active toast messages are deduplicated while distinct messages queue normally.
2. **TopBar Cleanup (`TopBar.tsx`):**
   - `? Methodology` button and top-bar logout icon are removed; breadcrumb renders `Workspace / {crumbTitle}` and user pill renders `FLEET MANAGER` badge for `yard`.
3. **SidebarNav Sign-Out Placement & Modal (`SidebarNav.tsx`):**
   - `Sign out` button is anchored in the bottom `.sidefoot` region and opens the `Sign out of Lotew Industrial` confirmation `ModalDialog` (Cancel preserves session; Confirm clears token and dispatches `Signed out` toast).
4. **Telemetry `SENSOR_GAP` & 2-Column Evaluation Grid (`TrendChartSvg.tsx`, `ActionEvaluationCard.tsx`):**
   - `TrendChartSvg` renders the `GAP` marker when `operating_context === 'SENSOR_GAP'` with null sensor channels.
   - `ActionEvaluationCard` with `columns={2}` renders `.eval-grid-2` layout alongside `ACT` / `WAIT` verdict cards.
5. **Responsive Breakpoints (`frontend/src/core/theme/appTheme.css`):**
   - `@media (max-width: 1120px)`: `.split` collapses to `1fr`.
   - `@media (max-width: 900px)`: `.side` narrows to `210px`; `.grid`, `.split`, `.eval-grid-2`, and `.four` collapse to `1fr`; `.stats` uses 2 columns.
   - `@media (max-width: 700px)`: `.chgrid` uses 2 columns.
   - `@media (max-width: 620px)`: `.app` switches to `display: block`; `.side` becomes static full-width header with horizontal scrolling `.nav` (`overflow: auto`, `white-space: nowrap`); `.tenant`, `.navlabel`, and `.crumb` hide to preserve viewport space; `.sidefoot` remains accessible inline with `margin-top: 8px`; `.role` caps at `max-width: 230px`.

---

## 4. Day 1 & Day 2 Deliverables Inventory

- **Day 1 Contracts & Samples:**
  - `docs/samples/stage_1_to_8_payloads.json`
  - `docs/metropt3_stage_json_reference.md`
  - `docs/schemas/` (4 JSON schemas)
  - `backend/tests/test_stage_json_contracts.py`
- **Day 2 Deliverables:**
  - `docs/lotew_industrial.postman_collection.json` (6 folders: Auth & Invites, Admin Governance, Yard Assets/Baselines/Claims, Operator Live Telemetry & Outcomes, Insurer Claim Replay & Verification, Negative Security & Guardrail Checks)
  - `frontend/src/test/uiRefinements.test.tsx` (4 unit/UI tests)
  - `docs/qa_verification_report.md` (this report)

---

## 5. Known Notes & Deferred Decisions

1. **`inspector` role & `/admin/standards` editability:** Temporarily disabled / read-only pending explicit product decision on re-enablement.
2. **Test environment note:** `backend/tests/` runs with `SUPABASE_URL=""` (local deterministic store/fixtures mode) for CI isolation; live Supabase Pro (`jnsgoawewnuopipltxqm`) connectivity was verified separately via running FastAPI server and smoke checks.
3. **React Router v6 future flags:** Vitest emits standard React Router v6 future flag warnings (`v7_startTransition`, `v7_relativeSplatPath`) and jsdom `AggregateError` on unmocked background `SidebarNav` `/tenants?customer_only=true` fetch during isolated component unit tests; all assertions pass cleanly.
