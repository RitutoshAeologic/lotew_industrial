# Lotew Industrial — React (TypeScript) Frontend Conversion & Architecture Guide

**Target Audience:** React Frontend Developer  
**Source Reference:** `lotew_role_based_prototype_v5.html` (`CR-01`–`CR-17`) + Updated FastAPI Backend (`lotew_industrial/backend`)  
**Backend Sync Status:** All backend realignment changes, the 8-stage pipeline, `A02` non-interpolation fix (`hydraulic_adapter.py`), DB migration `002_industrial_pipeline_and_ledger.sql`, and all UI domain endpoints are **implemented and verified on local `lotew_industrial` (`prototype-demo` branch; local changes pending push to remote)**.  
**Architectural Parity:** Mirrors the clean-architecture & coding standards of our Flutter Web codebase (`frontend/lib/`).

---

## 1. Mandatory Engineering & Industry Standards

Do **not** build a monolithic single-file React app. Follow every rule below strictly:

1. **Strict TypeScript (`strict: true`):**
   - Zero `any` types. Every API payload, store slice, table column, and component prop must have an explicit TypeScript interface in `src/core/models/` or `src/features/<feature>/models/`.
2. **Zero Hardcoded Strings, Colors, URLs, or Magic Numbers:**
   - Design tokens (`--blue: #3565d4`, `--ink: #19283d`, `--green: #16845b`, `--amber: #a96b13`, `--red: #bd4b4b`, `--bg: #f6f8fb`, `--line: #e7ecf2`) **must** live in `src/core/constants/appColors.ts` and `src/core/theme/appTheme.css`.
   - Spacing, breakpoints, and typography **must** live in `src/core/constants/appSpacing.ts` and `src/core/constants/appTextStyles.ts`.
   - Fictional demo entities, cycle constants (`1665`, `1811`, `1826`), and standard labels **must** live in `src/core/constants/appConstants.ts`.
   - All backend URLs **must** live in `src/core/network/apiEndpoints.ts` (never hardcoded inside components or services).
3. **No Inline Styles & No Raw HTML Injection:**
   - Never use `dangerouslySetInnerHTML` or concatenated HTML strings from `v5.html`. Convert all templates into typed JSX components.
   - Avoid inline `style={{ ... }}` in feature pages; use CSS Modules / Tailwind / shared theme classes.
4. **Repository Pattern (API + Mock Parity):**
   - Mirror `evidence_repository.dart`, `evidence_repository_api.dart`, and `evidence_repository_mock.dart`: every feature defines a repository interface with both an **API implementation** (Axios) and a **Mock implementation** (browser simulation from `v5.html`), switched via `VITE_USE_MOCK_API`.
   - Components must **never** call `fetch()` or `axios` directly.
5. **Centralized State Management (Zustand):**
   - Keep state isolated by domain:
     - `usePersonaStore` — active role (`admin` | `yard` | `operator` | `insurer`), active route, tenant metadata.
     - `useOperatorStore` — live asset selection (`EX-204`, `EX-117`, `LD-032`), live evaluations (`1811`/`1812`), `engineFailure` toggle, 4-part alert state.
     - `useReplayStore` — immutable `scenarioId` (`A` | `A2` | `B` | `C`), `currentMilestoneIndex`, `replaySpeed`, timer. **Strictly isolated from `useOperatorStore`.**
     - `useLedgerStore` — scenario hash chains (`A`, `A2`, `B`, `C`, `LIVE`), `trustedHeads`, tamper/verify state.
6. **Role-Based Route Guard (`RoleGuard`):**
   - Enforce route access per role (`/admin/*`, `/yard/*`, `/operator/*`, `/insurer/*`). Switching roles via `TopBar` must clear replay timers and redirect to that role's default landing route.
7. **Responsive & Print Support (Matching `v5.html` & `ResponsiveController`):**
   - Support all 3 breakpoints from `v5.html`: Desktop (`> 900px`), Tablet (`620px–900px`, 2-column stats, 1-column grids), Mobile (`< 620px`, horizontal nav strip, compact header), plus `@media print` (hide sidebar, topbar, buttons).
8. **Environment Configuration (`.env.example`):**
   - `VITE_API_BASE_URL=http://localhost:8000`
   - `VITE_USE_MOCK_API=false`
9. **Naming, Linting & Testing:**
   - `PascalCase.tsx` for components/pages, `use*.ts` for hooks/stores, `camelCase.ts` for repositories/utils, `UPPER_SNAKE_CASE` for constants.
   - Configure **ESLint + Prettier** and **Vitest + React Testing Library** (minimum unit tests: `canonicalJson`, `sha256`, `RoleGuard`, `useReplayStore` isolation, and 1-byte tamper failure).

---

## 2. Project Skeleton (React + TypeScript + Vite)

```text
src/
├── app/
│   ├── App.tsx                        # Root providers, router, Modal & Toast portals
│   └── routes.tsx                     # Role-guarded routes (/admin/*, /yard/*, /operator/*, /insurer/*)
├── core/
│   ├── constants/
│   │   ├── appColors.ts               # Color tokens (--blue, --ink, --green, --amber, --red, etc.)
│   │   ├── appConstants.ts            # Fictional demo entities, emails, cycle indices, standard IDs
│   │   ├── appSpacing.ts              # Sidebar (245px), TopBar (66px), breakpoints (900px, 620px)
│   │   └── appTextStyles.ts           # Typography & eyebrow/heading tokens
│   ├── models/
│   │   ├── authority.ts               # ActionEvaluationRequest, DecisionRecord8Field, ChainVerification*
│   │   └── replay.ts                  # ReplayEvaluationRequest, DecisionRecordResponse, TrajectoryEvent
│   ├── network/
│   │   ├── apiClient.ts               # Axios instance (baseURL from VITE_API_BASE_URL, error interceptor)
│   │   ├── apiEndpoints.ts            # Centralized FastAPI endpoint paths
│   │   └── networkException.ts        # Typed HTTP error -> maps to ENGINE_ERROR / EVALUATION UNAVAILABLE
│   ├── router/
│   │   └── RoleGuard.tsx              # Enforces role-scoped routes
│   ├── store/
│   │   ├── usePersonaStore.ts         # Active role & tenant header state
│   │   ├── useOperatorStore.ts        # Live operator workspace (isolated from Replay)
│   │   ├── useReplayStore.ts          # Immutable scenario replay (A, A2, B, C)
│   │   └── useLedgerStore.ts          # Hash chains & tamper/verify state
│   ├── theme/
│   │   └── appTheme.css               # Global CSS variables, responsive & @media print rules
│   └── utils/
│       ├── canonicalJson.ts           # Deterministic sorted-key JSON serialization (RFC 8785-style)
│       ├── formatters.ts              # Date, cycle, hash truncation, unit formatters
│       └── sha256.ts                  # Pure-JS / WebCrypto 64-char SHA-256 helper
├── shared/
│   └── components/
│       ├── AppShell.tsx               # SidebarNav + TopBar + DemoStrip (Reset Demo) + Outlet
│       ├── SidebarNav.tsx
│       ├── TopBar.tsx
│       ├── DemoStrip.tsx              # Yellow demonstration banner + Reset Demo + Engine Failure toggle
│       ├── PageHeader.tsx
│       ├── StatCard.tsx
│       ├── SectionCard.tsx
│       ├── StatusTag.tsx
│       ├── Callout.tsx
│       ├── DataTable.tsx
│       ├── ActionEvaluationCard.tsx   # Reusable 3-action evaluation list (ACT / WAIT / GET MORE EVIDENCE)
│       ├── DecisionRecordModal.tsx    # 8-semantic-field inspector + metadata + linked events
│       ├── Modal.tsx
│       └── Toast.tsx
└── features/
    ├── admin/
    │   ├── data/
    │   │   ├── adminRepository.ts
    │   │   ├── adminRepositoryApi.ts
    │   │   └── adminRepositoryMock.ts
    │   └── presentation/
    │       ├── AdminOverviewPage.tsx
    │       ├── TenantDirectoryPage.tsx
    │       ├── DatasetsPage.tsx
    │       ├── AdminAssetsPage.tsx
    │       ├── ActionStandardsPage.tsx
    │       └── UserManagementPage.tsx
    ├── yard/
    │   ├── data/
    │   │   ├── yardRepository.ts
    │   │   ├── yardRepositoryApi.ts
    │   │   └── yardRepositoryMock.ts
    │   └── presentation/
    │       ├── YardFleetPage.tsx
    │       ├── YardAssetsPage.tsx
    │       ├── HandoverBaselinePage.tsx
    │       ├── YardClaimsPage.tsx
    │       └── YardRecordsPage.tsx
    ├── operator/
    │   ├── data/
    │   │   ├── operatorRepository.ts
    │   │   ├── operatorRepositoryApi.ts
    │   │   └── operatorRepositoryMock.ts
    │   └── presentation/
    │       ├── LiveFleetPage.tsx       # Trend chart + channel grid + ActionEvaluationCard + 4-part AlertPanel
    │       ├── ActiveAlarmsPage.tsx
    │       ├── OperatorAssetsPage.tsx
    │       ├── OperationalDecisionsPage.tsx
    │       └── ActivityHistoryPage.tsx
    └── insurer/
        ├── data/
        │   ├── insurerRepository.ts
        │   ├── insurerRepositoryApi.ts
        │   └── insurerRepositoryMock.ts
        └── presentation/
            ├── ClaimPortfolioPage.tsx
            ├── ClaimReplayPage.tsx     # Timeline scrubber + cutoff quarantine + immutable scenarios + insurer note
            ├── RecordPacksPage.tsx
            └── VerifyIntegrityPage.tsx # Real chain & JSON file verification + tamper tests
```

---

## 3. Exact Backend Endpoints & Contract Mapping

Use these exact paths in `src/core/network/apiEndpoints.ts` (matching `lotew_industrial/backend`):

| Feature / Screen | Method & Endpoint | Request / Response Contract |
| :--- | :--- | :--- |
| **Live Evaluation (Operator)** | `POST /api/v1/industrial/authority/evaluate` | Request: `ActionEvaluationRequest` (`proposed_action`: `INSPECT_PUMP` \| `REPLACE_PUMP` \| `CONTINUE_OPERATION`). Returns `DecisionRecord8Field` (`ACT` \| `WAIT` \| `GET_MORE_EVIDENCE` \| `ENGINE_ERROR`). |
| **Action Standards (Admin)** | `GET /api/v1/industrial/authority/standards` | Returns `FROZEN_ILLUSTRATIVE_STANDARDS` (`STD-INSP-v1`, `STD-REPL-v1`, `STD-CONT-v1`). |
| **Retrospective Replay (Insurer)** | `POST /api/v1/industrial/replay/evaluate` | Request: `{ tenant_id, asset_id, cutoff_cycle, scenario_id }` (`SCENARIO_A` \| `SCENARIO_A2`). Returns `DecisionRecordResponse` + `evaluations_by_action[]` + `reconstructed_trajectory[]`. |
| **Demo Fixtures** | `GET /api/v1/industrial/replay/demo-fixtures` | Returns fictional demo personas, `CASE-DEMO-204`, `POL-DEMO-8812`, and monotonic cycles (`1665 → 1811 → 1826`). |
| **Operator Live Decision** | `POST /api/v1/industrial/operations/alert-action` | Logs `DISMISS_ALERT` or `RAISE_SERVICE_REQUEST`. Returns `execution_confirmed: false`, `outcome_status: "UNKNOWN"`. **Never mutates replay.** |
| **Insurer Independent Note** | `POST /api/v1/industrial/claims/determine` | Stores insurer's own note (`INDEPENDENT_INSURER_RECORD_NOT_LOTEW_CORE`) separately from Lotew Core. |
| **Chain & Tamper Verification** | `POST /api/v1/industrial/records/verify` | Request: `{ records, trusted_head_hash }`. Recomputes 64-char SHA-256 hashes & links; fails on 1-byte tamper, swap, or removal. |
| **Full 8-Stage Pipeline** | `POST /api/v1/industrial/pipeline/execute` | Runs Quality Gate (400/422/409/partial fault) → Cleanup → Backbone/Transition → Industrial SPIN (4 evaluators) → AuthorityEngine. |
| **Append Later Outcome** | `POST /api/v1/industrial/records/{record_id}/outcomes` | Appends `LaterOutcomeEvent` as a linked event without altering the sealed `canonical_data_sha256` digest. |
| **Decision Pack ZIP Export** | `GET /api/v1/industrial/claims/{claim_id}/dossier` | Downloads ZIP with `decision_record.json`, `decision_summary_report.txt`, and `verify_chain.py`. |
| **Evidence Ingestion & Timeline** | `POST /api/v1/industrial/evidence/ingest-cycle`<br>`GET /api/v1/industrial/evidence/timeline` | UCI Hydraulic 17-sensor cycle ingestion (`1..2205`) and chronological timeline. |

### Contract Alignment Notes (`v5.html` vs. Backend)
* **Action Keys:** Map `v5.html` UI keys (`inspect`, `replace`, `continue`) cleanly to backend enum values (`INSPECT_PUMP`, `REPLACE_PUMP`, `CONTINUE_OPERATION`) in a single mapper inside `core/constants/appConstants.ts`.
* **Freshness & Standard Labels:** `v5.html` displays illustrative `STD-INSPECT v0.1-demo` (6-cycle freshness), while backend `authority_engine.py` uses `STD-INSP-v1` (10-cycle freshness). Render the `required_standard` string directly from the backend response when `VITE_USE_MOCK_API=false`, and keep both labeled `ILLUSTRATIVE`.
* **Demo Identities:** Use `Demo Rental Yard` (`manager@yard.example.test`), `Demo Contractor Ltd` (`operator@contractor.example.test`), and `Demo Insurer Co.` (`claims@insurer.example.test`) consistently in `appConstants.ts`.

### Backend Pipeline Gaps Resolved (Implemented & Verified: `23/23` Pytest Passing)

| Missing Part in `lotew_industrial` | Solution Implemented |
| :--- | :--- |
| **1. Quality Gate Bifurcated Routing & Conflicting Duplicates (`A02`)** | Implemented Quality Gate routing in `industrial_pipeline.py`: drops malformed/non-monotonic timestamps at gateway (`400`/`422`, zero DB write), routes PLC fault codes (`-999.0`, `9999.0`, `-32768.0`, `NaN`/`Inf`) to `rejected_artifacts` while preserving usable channels, handles idempotent retries (`200`), and flags conflicting duplicates (`409`). |
| **2. Cleanup Audit & Raw Transition Survival (`A04`)** | Added `CleanupAuditRecord` preserving `raw_deltas` so physically plausible abrupt drops (e.g., `-16.0 bar` in 1 cycle) are never silently wiped out. |
| **3. Append-Only Backbone, Transition & Baseline Validity (`A03`)** | Implemented `BackboneEventRecord` (`prev_event_id` linked list), `TransitionRecordModel` (`delta_vs_previous` + zero-division-guarded slew rate), and `evaluate_baseline_validity()` (10 stable unverified cycles stay `UNVERIFIED_STABILITY`; unknown drift stays `UNKNOWN`). |
| **4. Industrial SPIN Engine (4 Evaluators + Descriptive Composer)** | Implemented `run_spin()` with `IntegrityEvaluator`, `TransitionPlausibilityEvaluator`, `TemporalConsistencyEvaluator`, and `CrossSourceConsistencyEvaluator` (`provenance_group` aware), feeding `AuthorityEngine` strictly as descriptive context (`state_confidence` cannot override `ActionStandard`). |
| **5. Linked Outcome Appending Without Hash Mutation (`A09`/`A10`)** | Added `POST /api/v1/industrial/pipeline/execute` and `POST /api/v1/industrial/records/{record_id}/outcomes` in `replay.py` so later execution/outcomes append as linked events without changing `canonical_data_sha256`. |

### Workspace & UI Domain Endpoints (Implemented on Local Backend — Ready for React Wiring)

All previously missing UI domain endpoints are now implemented in `lotew_industrial/backend/app/api/v1/workspace.py` and `replay.py` (local `prototype-demo` branch, pending push to remote):

| Role / Screen | UI Data / Action in `v5.html` | Live Backend Endpoint (Local `lotew_industrial`) |
| :--- | :--- | :--- |
| **Admin · Overview** | Tenant, asset, user, sealed record counts | `GET /api/v1/industrial/admin/overview` |
| **Admin · Tenants** | `tenants` list + `Create tenant` | `GET / POST /api/v1/industrial/tenants` |
| **Admin · Datasets** | Dataset registry (`UCI Hydraulic` pilot + deferred list) | `GET /api/v1/industrial/datasets` |
| **Admin & Yard · Assets** | `adminAssets` / `yardAssets` + `Add asset` | `GET / POST /api/v1/industrial/assets` |
| **Admin · Users** | `usersList` (`Invite`, `Edit`, `Delete`) | `GET / POST / PATCH / DELETE /api/v1/industrial/users` |
| **Yard · Handover Baseline** | Recorded handover measurements (`EX-204`, `BOB-018`, `EX-117`) | `GET /api/v1/industrial/assets/{asset_id}/baseline` |
| **Yard & Insurer · Claims** | Claims portfolio + `New claim` | `GET / POST /api/v1/industrial/claims` |
| **Yard & Insurer · Records** | `recordsTable` list + single-record JSON export | `GET /api/v1/industrial/records`, `GET /api/v1/industrial/records/{record_id}` |
| **Operator · Live Fleet** | Live channel readings + real UCI `history_series` per asset | `GET /api/v1/industrial/assets/{asset_id}/telemetry` |
| **Operator · Decisions & History** | `operatorDecisions` log & `activityTimeline` | `GET /api/v1/industrial/operations/decisions`, `GET /api/v1/industrial/operations/history` |
| **Insurer · Replay (`A`, `A2`, `B`, `C`)** | All 4 isolated scenarios | `POST /api/v1/industrial/replay/evaluate` (`SCENARIO_A`, `SCENARIO_A2`, `SCENARIO_B`, `SCENARIO_C`) |

---

## 4. Mandatory Refinements Over `v5.html` (Zero-Loophole Checklist)

1. **Explicit `WAIT` Safety Warning (`A07`):**
   - Whenever `CONTINUE_OPERATION` returns `WAIT`, render a visible warning badge/callout: **`WAIT — Does NOT authorize continued operation.`**
2. **Real Historical Trend Chart (Fixes `v5.html` "Not Done" Item):**
   - Replace the looping CSS animation (`streammove`) with a data-driven SVG/chart plotting actual UCI cycle readings (`PS1`, `FS1`, `TS1`) or `/evidence/timeline` data.
3. **Label Monotonic Cycles Clearly:**
   - Show caption on the Replay scrubber: *"Illustrative monotonic cycle index (1665 → 1811 → 1826) grounded in UCI Hydraulic sensor profiles."*
4. **Surface 8 Semantic Fields in Tables + Modal (`CR-08`):**
   - Keep `DecisionRecordModal` for full inspection, and show separate columns in `OperationalDecisionsPage` and `RecordPacksPage`: `Proposed Action | Lotew Verdict | Decision Owner | Execution | Later Outcome`.
5. **Fail-Safe Engine Error Handling (`CR-14` / `A10`):**
   - On HTTP `5xx`, network error, or `simulate_engine_failure`, render `EVALUATION UNAVAILABLE (Technical failure — not a verdict and not ACT)`. Never fall back to `ACT`.
6. **Zero Real Brands / Zero Claim-Denial Conclusions (`CR-05`, `CR-10`):**
   - Never display `Allianz`, `Titan Rentals`, `Apex Excavations`, `TÜV SÜD`, `POL-ALLZ-8812`, `RECOMMEND CLAIM DENIAL`, `APPROVE PAYOUT`, or `Clause 3.1/4.2 Breach`.

---

## 5. End-to-End Flow, Exact JSON Contracts & Usage (For Frontend Team)

### 5.1 How the Data Flows Across the 4 Roles

```text
[1. Admin]    GET /authority/standards   ──► Displays frozen ActionStandards (STD-INSP-v1, STD-REPL-v1, STD-CONT-v1)
              GET/POST /tenants, /users, /assets, /datasets

[2. Yard]     GET /assets/{id}/baseline  ──► Displays recorded handover measurements (NOT "100% healthy")
              GET/POST /claims           ──► Submits demo claim (Lotew never auto-decides claims)

[3. Operator] GET /assets/{id}/telemetry ──► Plots real history_series + 4-channel grid (1 gateway = 1 source)
              POST /authority/evaluate   ──► Evaluates Inspect / Replace / Continue separately on same evidence
              POST /pipeline/execute     ──► Runs full 8-stage Quality Gate -> Backbone -> SPIN -> Authority
              POST /operations/alert-action ──► Logs operator decision (execution_confirmed=false, outcome=UNKNOWN)
              POST /records/{id}/outcomes   ──► Appends execution/outcome later WITHOUT altering SHA-256 hash

[4. Insurer]  POST /replay/evaluate      ──► Replays immutable Scenario A / A2 / B / C at cutoff_cycle
              POST /claims/determine     ──► Saves insurer's own independent note (outside Lotew Core)
              GET /records & /records/{id} ──► Exports exact selected 8-field JSON record
              POST /records/verify       ──► Verifies 64-char SHA-256 hashes & chain links (fails on 1-byte tamper)
```

---

### 5.2 Exact JSON Contracts & Usage Examples

#### A. Evaluate a Proposed Action (`POST /api/v1/industrial/authority/evaluate`)
**Usage:** Call once per proposed action (`INSPECT_PUMP`, `REPLACE_PUMP`, `CONTINUE_OPERATION`) on `LiveFleetPage`.

**Request JSON:**
```json
{
  "tenant_id": "TEN-DEMO-YARD-01",
  "asset_id": "EX-204",
  "proposed_action": "REPLACE_PUMP",
  "cutoff_cycle": 1811,
  "cutoff_time": "2024-01-01T11:26:10Z",
  "state_confidence": 0.91,
  "simulate_engine_failure": false,
  "observations": [
    {
      "tenant_id": "TEN-DEMO-YARD-01",
      "asset_id": "EX-204",
      "cycle_id": 1811,
      "event_time": "2024-01-01T11:26:00Z",
      "ingestion_time": "2024-01-01T11:26:02Z",
      "available_time": "2024-01-01T11:26:05Z",
      "independent_inspection_present": false,
      "channels": [
        { "channel": "PS1", "value": 145.0, "unit": "bar", "provenance_group": "PLC_GATEWAY_01" },
        { "channel": "FS1", "value": 17.5, "unit": "L/min", "provenance_group": "PLC_GATEWAY_01" },
        { "channel": "TS1", "value": 37.5, "unit": "degC", "provenance_group": "PLC_GATEWAY_01" }
      ]
    }
  ]
}
```

**Response JSON (`DecisionRecord8Field`):**
```json
{
  "evaluation_id": "EVAL-A1B2C3D4E5F6",
  "record_id": "DR-EX-204-REPL-1811",
  "tenant_id": "TEN-DEMO-YARD-01",
  "asset_id": "EX-204",
  "cutoff_cycle": 1811,
  "proposed_action": "REPLACE_PUMP",
  "evidence_available": [
    "PS1=145.0 bar [group=PLC_GATEWAY_01, UNCONFIRMED]",
    "FS1=17.5 L/min [group=PLC_GATEWAY_01, UNCONFIRMED]",
    "TS1=37.5 degC [group=PLC_GATEWAY_01, UNCONFIRMED]",
    "Descriptive state_confidence=0.91 (non-authoritative)"
  ],
  "missing_evidence": [
    "INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)"
  ],
  "required_standard": "STD-REPL-v1 v1.0.0 (ILLUSTRATIVE_HYDRAULIC_STANDARD (Appendix B.3))",
  "verdict": "GET_MORE_EVIDENCE",
  "rationale": "Cannot establish REPLACE_PUMP under STD-REPL-v1 v1.0.0: missing INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required).",
  "decision_owner": {
    "lotew_evaluator": "Lotew Core Authority Engine v2.0",
    "operational_owner": "Demo Site Supervisor (Pending operational decision)"
  },
  "later_outcome": "UNKNOWN",
  "what_would_change_this": "Provide INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required).",
  "does_not_authorize_operation": true,
  "independent_sources_count": 1,
  "excluded_fault_channels": [],
  "canonical_data_sha256": "<64-char hex>",
  "previous_hash": "<64-char hex>",
  "block_hash": "<64-char hex>",
  "block_index": 1
}
```
> **Frontend Rule:** If `verdict === "WAIT"` on `CONTINUE_OPERATION` (or `does_not_authorize_operation === true`), always show: `"WAIT — Does NOT authorize continued operation."` If `verdict === "ENGINE_ERROR"` or HTTP `5xx`, show `"EVALUATION UNAVAILABLE (Not ACT)"`.

---

#### B. Retrospective Replay (`POST /api/v1/industrial/replay/evaluate`)
**Usage:** Call on `ClaimReplayPage` whenever the user switches `scenario_id` (`SCENARIO_A`, `SCENARIO_A2`, `SCENARIO_B`, `SCENARIO_C`) or moves the `cutoff_cycle` slider (`1665`, `1811`, `1826`).

**Request JSON:**
```json
{
  "tenant_id": "TEN-DEMO-YARD-01",
  "asset_id": "EX-204",
  "cutoff_cycle": 1811,
  "scenario_id": "SCENARIO_A"
}
```
**Key Response Fields:**
- `evaluations_by_action`: array of 3 evaluations (`INSPECT_PUMP`, `REPLACE_PUMP`, `CONTINUE_OPERATION`) at `cutoff_cycle`
- `reconstructed_trajectory`: chronological events available strictly up to `cutoff_cycle`
- `later_outcome`: `"UNKNOWN"` at `1811`, or `"SIMULATED_OUTCOME: ..."` at `1826` (never used as an evaluation input)

---

#### C. Operator Decision & Linked Outcome (`POST /operations/alert-action` & `POST /records/{record_id}/outcomes`)
**Usage:**
1. Clicking `Raise service request` or `Dismiss alert` calls `POST /api/v1/industrial/operations/alert-action`:
```json
{
  "asset_id": "EX-204",
  "cycle_id": 1811,
  "action": "RAISE_SERVICE_REQUEST",
  "operator_user_id": "operator@contractor.example.test"
}
```
Response always has `"execution_confirmed": false` and `"outcome_status": "UNKNOWN"`.
2. Clicking `Record confirmed execution` or `Record outcome` appends a linked event via `POST /api/v1/industrial/records/{record_id}/outcomes`:
```json
{
  "event_type": "EXECUTION_CONFIRMED",
  "detail": "Service visit confirmed by technician (simulated).",
  "recorded_by": "operator@contractor.example.test"
}
```
This updates `linked_events` and `later_outcome` **without changing `canonical_data_sha256`**.

---

#### D. Verify Chain & Tamper Test (`POST /api/v1/industrial/records/verify`)
**Usage:** Call on `VerifyIntegrityPage` when clicking `Verify chain` or after tampering with a record in `useLedgerStore`.

**Request JSON:**
```json
{
  "records": [ "<DecisionRecord8Field objects>" ],
  "trusted_head_hash": "<64-char block_hash of last pristine record>"
}
```
**Response JSON:**
```json
{
  "verified": false,
  "head_match": true,
  "reason": "Content hash or chain link mismatch detected.",
  "entries": [
    {
      "record_id": "DR-EX-204-INSP-1811",
      "block_index": 1,
      "content_hash_match": false,
      "chain_link_match": true,
      "status": "TAMPER_OR_LINK_MISMATCH"
    }
  ]
}
```

---

## 6. Workspace Endpoint Contracts, Operator Flows, Verify Modes & Vite Setup

### 6.1 Exact TypeScript Contracts for All 11 `workspace.py` Endpoints + `upload-rig-zip`

```ts
// 1. GET /api/v1/industrial/admin/overview
export interface AdminOverviewResponse {
  tenants_count: number;
  assets_count: number;
  users_count: number;
  sealed_records_count: number;
  is_simulated_demo: boolean;
}

// 2. GET & POST /api/v1/industrial/tenants
export interface TenantItem { id: string; name: string; industry: string; access: string; }
export interface TenantCreateRequest { name: string; industry?: string; access?: string; }

// 3. GET /api/v1/industrial/datasets
export interface DatasetsResponse {
  pilot_enabled: string;
  datasets: Array<{ name: string; tenant: string; format: string; records: string; status: 'PILOT_ENABLED' | 'DEFERRED'; }>;
}

// 4. GET & POST /api/v1/industrial/assets  (+ optional .zip upload)
export interface AssetItem { asset_id: string; tenant: string; type: string; components: string[]; status: string; }
export interface AssetCreateRequest { asset_id: string; tenant_name: string; asset_type?: string; components: string[]; }
// Add New Asset Modal Flow:
// Step 1: Send JSON to POST /api/v1/industrial/assets
// Step 2 (if .zip chosen): Send multipart/form-data (file, tenant_id, asset_id) to POST /api/v1/industrial/evidence/upload-rig-zip

// 5. GET /api/v1/industrial/assets/{asset_id}/baseline
export interface AssetBaselineResponse {
  asset_id: string;
  cycle: number;
  baseline_version: string;
  validity_status: string;
  note: string;
  channels: Array<{ channel: string; value: number; unit: string; band: string; }>;
}

// 6. GET /api/v1/industrial/assets/{asset_id}/telemetry
export interface AssetTelemetryResponse {
  asset_id: string;
  cycle: number;
  provenance_group: string;
  source_count: number;
  channels: Array<{ channel: string; value: number; unit: string; delta_pct: number; }>;
  history_series: Array<{ cycle: number; ps1: number | null; fs1: number; ts1: number; }>;
}

// 7. GET / POST / PATCH / DELETE /api/v1/industrial/users
export interface UserItem { id: number; name: string; email: string; role: string; scope: string; status: string; }
export interface UserCreateRequest { name: string; email: string; role: string; scope: string; }
export interface UserUpdateRequest { role?: string; scope?: string; status?: string; }
// Note: DELETE /users/{id} for "admin@lotew.io" is protected and returns HTTP 400.

// 8. GET & POST /api/v1/industrial/claims
export interface ClaimItem {
  claim_id: string; asset_id: string; rental_party: string;
  component: string; amount_demo_usd: number; status: string;
}
export interface ClaimCreateRequest {
  asset_id: string; rental_party?: string; component_name: string; amount_demo_usd: number;
}

// 9. GET /api/v1/industrial/records  &  GET /api/v1/industrial/records/{record_id}
// Returns DecisionRecord8Field[] / DecisionRecord8Field (exact shape in Section 5.2.A)

// 10. GET /api/v1/industrial/operations/decisions & GET /api/v1/industrial/operations/history
export interface OperatorDecisionLogItem {
  asset_id: string; cycle_id: number; action: string; operator_user_id: string;
  execution_confirmed: boolean; outcome_status: string; recorded_at: string;
}
export interface OperatorHistoryItem { title: string; detail: string; timestamp: string; }
```

### 6.2 Explicit Wiring for `v5.html` Operator Flows (`A08` & 4-Part Alert)
1. **`Add simulated independent inspection report` (`A08` Reassessment):**
   - Calls `POST /api/v1/industrial/authority/evaluate` (or `/pipeline/execute`) **3 times** (for `INSPECT_PUMP`, `REPLACE_PUMP`, `CONTINUE_OPERATION`) at `cutoff_cycle: 1812` with `independent_inspection_present: true` and `inspection_provenance_group: "INDEPENDENT_INSPECTION_01"`.
   - **Important `REPLACE_PUMP` 4-Cycle Rule:** In `authority_engine.py`, `REPLACE_PUMP` requires **4 degraded causal cycles** (`PS1 < 146.0` AND `FS1 < 18.0`) in `observations[]` in addition to the independent inspection. Always pass the 4 degraded cycles (`1809, 1810, 1811, 1812`) in `observations[]` so `REPLACE_PUMP` flips `GET_MORE_EVIDENCE` ➔ `ACT` (instead of `WAIT`).
   - Previous Cycle `1811` evaluations remain in `liveHistory` marked **`Superseded (kept)`** (never overwritten).
2. **`Record confirmed execution (simulated)` & `Record outcome (simulated)`:**
   - Call `POST /api/v1/industrial/records/{record_id}/outcomes` with `event_type: "EXECUTION_CONFIRMED"` and `event_type: "OUTCOME_OBSERVED"`, respectively, so they persist as linked events on the live chain. (`POST /authority/evaluate` automatically stores issued records in `sealed_records`, and `DR-LIVE-1811-*` records are pre-seeded at startup so `GET /records` and `POST /records/{id}/outcomes` never return 404).
3. **Supabase Persistence Status:**
   - Migration `002_industrial_pipeline_and_ledger.sql` is applied and live-verified on Supabase (`accepted_artifacts`, `rejected_artifacts`, `cleanup_audit`, `backbone_events`, `transition_records`, `baseline_versions`, `spin_results`, `action_standards`, `linked_events`, `claims`).
   - `tenants`, `assets`, `users`, and `operations` remain in-memory demo registries (`@lru_cache()`) for Sprint 2 until full Auth/RBAC persistence is enabled.

### 6.3 Required Tamper & Verification Modes (`VerifyIntegrityPage`)
Must preserve all 4 modes from `v5.html` (`A09`):
1. **Change 1 character (`byte`):** Mutate 1 character in `rationale` (or `detail`) without updating `canonical_data_sha256` ➔ `Verify chain` fails.
2. **Swap with next (`swap`):** Swap two adjacent entries ➔ chain link & sequence fail.
3. **Remove record (`remove`):** Delete any entry (including the last entry) ➔ `trusted_head_hash` / chain length check fails.
4. **Restore original chain** + **Exported `.json` File Verifier (`verifyFile`):** Upload `lotew-demo-record-<id>.json`, recompute `sha256(canon(entry))`, check `prev_hash` linkage, and verify against the active ledger/trusted head.

### 6.4 Vite Dev Proxy & FastAPI SPA Serving
Add `vite.config.ts` proxy so React dev server (`http://localhost:5173`) forwards `/api` cleanly without CORS issues (`http://localhost:5173` is also enabled in `backend/app/core/config.py`):
```ts
// vite.config.ts
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
      '/health': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
});
```
> **Production / Single-Origin Build:** `backend/app/main.py` now prefers `frontend/dist` (with SPA fallback to `index.html` for client-side routes like `/insurer/replay`) and falls back to `frontend/build/web` if `dist` is not built yet.


