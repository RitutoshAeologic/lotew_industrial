# Lotew Industrial (MetroPT-3) — 8-Stage JSON Reference & Contract Guide

> **Source of Truth:** Captured directly from live FastAPI routes on `prototype-demo` (`docs/samples/stage_1_to_8_payloads.json`).  
> **Active Equipment / Dataset:** `metropt3_air_compressor` (`APU-TRN-01`, Porto Metro Train Air Compressor, UCI #791).

---

## 1. Stage-by-Stage Endpoint & Field Dictionary

### Stage 1 — Ingestion & Telemetry Feed
- **Endpoints:**
  - `GET /api/v1/industrial/assets/{asset_id}/telemetry?episode=APR_18` *(Roles: `admin`, `yard`, `operator`, `insurer`)*
  - `POST /api/v1/industrial/evidence/ingest-cycle` *(Roles: `admin`, `yard`, `operator`)*
- **Request (`IngestCycleRequest`):**
  - `cycle_id` (`int`, required) — Window/cycle index (e.g., `1085`)
  - `tenant_id` (`string`) — e.g., `"metro_porto"`
  - `asset_id` (`string`) — e.g., `"APU-TRN-01"`
  - `profile_id` (`string | null`) — `"metropt3_air_compressor"`
  - `episode_id` (`string | null`) — `"APR_18"`, `"MAY_29"`, `"JUN_05_08"`, `"FEB_HEALTHY"` *(Provisional)*
  - `simulate_packet_loss_pct` (`number`), `simulate_distortion` (`string | null`)
- **Response (`GET /telemetry`):**
  - `asset_id` (`string`), `profile_id` (`string`), `episode_id` (`string`)
  - `operating_context` (`object`: `mode`, `provenance`, `signal_basis`)
  - `wait_restrictions` (`array` of active safety restrictions, e.g., `LPS=1`, `Oil_level=0`)
  - `timestamps` (`object`: `event_time`, `documented_time`, `ingestion_time`, `available_time` — ISO-8601 UTC)
  - `channels` (`array` of `{ channel, value, unit, status, nominal, threshold }`)
  - `history_series` (`array` of windowed points with `GAP` honesty preserved)

### Stages 2–6 — 8-Stage Pipeline Execution (Quality Gate, Cleanup Audit, Operating Context, Backbone, SPIN)
- **Endpoint:** `POST /api/v1/industrial/pipeline/execute` *(Roles: `admin`, `operator`)*
- **Request (`PipelineExecuteRequest`):**
  - `tenant_id` (`string`), `asset_id` (`string`), `profile_id` (`string`)
  - `proposed_action` (`ProposedActionType`, required): `"INSPECT_COMPRESSOR" | "CONTINUE_OPERATION" | "ISOLATE_OR_REPAIR" | "POST_REPAIR_RESTART"`
  - `cutoff_time` (`ISO-8601 datetime`), `cutoff_cycle` (`int`), `ttl_seconds` (`int`, default `900`)
  - `observations` (`CausalObservationInput[]`, required) and `observation` (`CausalObservationInput`, required):
    - Each `CausalObservationInput` contains `observation_id`, `operating_context`, `cycle_id`, `event_time`, `documented_time`, `ingestion_time`, `available_time`, and `channels` (`ChannelReading[]` — **must be a list of `{ channel, value, unit, provenance_group, is_fault }`, not a dict**).
- **Response (`EndToEndPipelineResponse`):**
  - `quality_gate` — Faulted vs usable channels summary
  - `cleanup_audit` — Raw vs cleaned delta audit preserving abrupt physical transitions
  - `operating_context` — Classified mode (`LOADED`, `UNLOADED`, `OFFLINE`, `STARTUP`, `SENSOR_GAP`, `CONFLICTING`) + `provenance`
  - `backbone_transition` — Consecutive degraded `LOADED` windows & BL-v2 clean window counts
  - `spin_summary` — Descriptive 4-evaluator summary (never overrides missing mandatory evidence)
  - `decision_record` — Sealed 8-field `DecisionRecord8Field`

### Stage 4 — Operating Context Classification Modes
- **Classifier (`operating_context.py`):**
  - `LOADED` — `Motor_current ~7.1 A`, `COMP=0`, `TP2 ~8.4 bar`
  - `UNLOADED` — `Motor_current ~4.3 A`, `COMP=1`, `TP2 ~0.2 bar`
  - `OFFLINE` — `Motor_current ~0.0 A`, `TP2=0.0`, `TP3=0.0`
  - `SENSOR_GAP` — Missing/null channels (never interpolated across gaps)

### Stage 7 — Authority Engine 8-Field Sealed Decisions
- **Endpoint:** `POST /api/v1/industrial/authority/evaluate` *(Roles: `admin`, `operator`)*
- **Request (`ActionEvaluationRequest`):** Same as `PipelineExecuteRequest` (with `observations[]` and optional `baseline: BaselineRecord`).
- **Response (`DecisionRecord8Field`):**
  - `record_id` (`string`, e.g., `"DR-APU-TRN-01-INSP-1085"`)
  - `verdict` (`"ACT" | "WAIT" | "GET_MORE_EVIDENCE"`)
  - `proposed_action` (`string`)
  - `required_standard` (`string`, e.g., `"STD-COMP-INSP-v1"`, `"STD-COMP-CONT-v1"`)
  - `evidence_available` (`array`), `missing_evidence` (`array`)
  - `rationale` (`string`)
  - `decision_owner` (`string`), `later_outcome` (`string | null`)
  - `canonical_data_sha256` (`64-char hex`), `previous_hash` (`string`), `block_hash` (`string`)
  - `expires_at` (`ISO-8601 | null`), `supersedes_decision_id` (`string | null`)

### Stage 8 — Linked Outcomes, TTL Expiry & Claim-Scoped Replay
- **Expiry Status:** `GET /api/v1/industrial/operations/expiry-status` *(Roles: `admin`, `yard`, `operator`)*
  - Returns active TTL status, `ttl_seconds` (`900`), and any `GET_MORE_EVIDENCE` expiry transitions (`supersedes_decision_id`).
- **Claim Timeline:** `GET /api/v1/industrial/claims/{claim_id}/timeline` *(Roles: `admin`, `yard`, `insurer` — insurer strictly scoped to assigned `insurer_org_id`)*
  - Returns `claim` (`claim_id`, `incident_start_time`, `incident_end_time`, `replay_scope`) + `timeline[]` within `CLAIM_WINDOW_ONLY`.
- **Claim Replay Evaluation:** `POST /api/v1/industrial/replay/evaluate-claim` *(Roles: `admin`, `insurer`)*
  - Request: `{ "claim_id": "CLM-APUTRN01-2020-04", "cutoff_time": "...", "proposed_action": "INSPECT_COMPRESSOR" }`
  - Evaluates strictly with `available_time <= cutoff_time` (no future leakage).
- **Append Linked Outcome:** `POST /api/v1/industrial/records/{record_id}/outcomes` *(Roles: `admin`, `yard`, `operator`)*
  - Request (`LaterOutcomeEvent`): `{ "event_type": "execution", "detail": "...", "recorded_by": "operator@..." }`
  - Appends to `industrial.linked_events` (and `outcomes.canonical_outcomes` for `OUTCOME_OBSERVED`) **without mutating** `canonical_data_sha256`.

---

## 2. Outdated Hydraulic Spec vs Updated MetroPT-3 Diff Table

| Area | Outdated Hydraulic Spec | Updated MetroPT-3 Implementation |
| --- | --- | --- |
| **Asset & Tenant** | `EX-204` (`titan_rentals`) | `APU-TRN-01` (`metro_porto`) |
| **Primary Channels** | `PS1` (bar), `FS1` (L/min), `TS1` (°C), `VS1` (mm/s) | `TP2` (bar), `TP3` (bar), `Oil_temperature` (°C), `Motor_current` (A), `DV_pressure` (bar), `COMP`, `LPS`, `Oil_level`, `DV_electric` |
| **Timestamp Model** | Single cycle timestamp | 4 distinct timestamps: `event_time`, `documented_time`, `ingestion_time`, `available_time` |
| **Operating Mode** | Implicit steady-state cycle | Explicit `operating_context` (`LOADED`, `UNLOADED`, `STARTUP`, `OFFLINE`, `SENSOR_GAP`, `CONFLICTING`) |
| **TTL & Expiry** | Static manual re-check | `ttl_seconds = 900`, `expires_at`, `supersedes_decision_id`, `GET /operations/expiry-status` |
| **Claim Replay Scope** | Unscoped global replay (`SCENARIO_A..C`) | Claim-scoped `claim_id`, `incident_start_time` / `incident_end_time`, `replay_scope`, `/claims/{id}/timeline`, `/replay/evaluate-claim` |
| **Action Standards** | `INSPECT_PUMP`, `REPLACE_PUMP` | `INSPECT_COMPRESSOR`, `CONTINUE_OPERATION`, `ISOLATE_OR_REPAIR`, `POST_REPAIR_RESTART` |
| **Active Roles** | 5 roles (including `inspector`) | **4 active roles** (`admin`, `yard`, `operator`, `insurer`); `inspector` disabled in `c260ce1` |

---

## 3. Provisional Rules Marker (Pending Client Confirmation)

- `PROVISIONAL_ILLUSTRATIVE`: **900s (15-min) Evidence Freshness TTL**
- `PROVISIONAL_ILLUSTRATIVE`: **MetroPT-3 Showcase Episodes** (`APR_18`, `MAY_29`, `JUN_05_08`, `FEB_HEALTHY`)
- `PROVISIONAL_ILLUSTRATIVE`: **4 consecutive degraded `LOADED` windows** requirement for `ISOLATE_OR_REPAIR`
- `PROVISIONAL_ILLUSTRATIVE`: **6 consecutive clean `LOADED` windows** for Post-Repair Baseline v2 (`STAGE_1_UNVERIFIED_STABILITY`)

---

## 4. Observed Mismatches, Loopholes & Recommendations (Day 1 Audit)

1. **Safety Loophole — `LPS=1` Masked by `VERIFIED_BASELINE` in `authority_engine.py`:**
   - *Observed:* When `POST /authority/evaluate` was called for `CONTINUE_OPERATION` with `LPS=1.0` (Low Pressure Switch active) and no explicit `baseline` (defaulting to `UNVERIFIED_STABILITY`), Gate 3 returned `GET_MORE_EVIDENCE` (`missing: VERIFIED_BASELINE`) instead of Gate 4's `WAIT`.
   - *Recommendation:* Hard operational safety locks (`LPS == 1` or `Oil_level == 0`) should evaluate **before** baseline-maturity `GET_MORE_EVIDENCE` checks for `CONTINUE_OPERATION`, so an active safety trip always issues `WAIT` (`does_not_authorize_operation`) rather than asking for baseline evidence.
2. **Crash Loophole — `POST /evidence/ingest-cycle` Returns HTTP 500 When Raw UCI CSV Is Absent:**
   - *Observed:* Because the 208 MB UCI #791 CSV is not committed to `backend/data/metropt/`, calling `POST /evidence/ingest-cycle` raises an unhandled `FileNotFoundError` → **HTTP 500**.
   - *Recommendation:* Catch `FileNotFoundError` and return a clean **HTTP 404 / 503** with instructions, or fall back to seeded `evidence_streams` windows when running in demo mode.
3. **Contract Mismatch — `why_code` Is `None` in `DecisionRecord8Field`:**
   - *Observed:* Live `ACT`, `WAIT`, and `GET_MORE_EVIDENCE` responses all return `why_code: null` (details live in `rationale` and `missing_evidence[]`).
   - *Recommendation:* Either populate deterministic `why_code` enums (e.g., `SAFETY_LOCK_LPS`, `TTL_EXPIRED`, `BASELINE_UNVERIFIED`) or remove `why_code` from UI/doc expectations.
4. **Handover Plan Mismatch — `inspector` Role Disabled & `backend/.venv` Missing:**
   - *Observed:* `inspector` returns `403` (`c260ce1`), and `python3 -m pytest` is used instead of `backend/.venv/bin/pytest`. Also, 2 existing tests fail against live Supabase (`users_roles` vs in-memory mutation; 5 `dataset_profiles` vs `== 4` assertion).
