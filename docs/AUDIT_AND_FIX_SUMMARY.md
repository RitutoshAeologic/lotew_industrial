# Lotew Industrial (MetroPT-3 MVP) — Comprehensive Audit, Gaps & Industry Fix Summary

**Baseline:** Commit `34a0c5d` (`prototype-demo`) | **Frontend Tests:** Vitest `10/10` passed, `tsc` `0` errors | **Backend Tests:** Pytest `29/32` passed (`3` failed)

---

## 1. What Is Already Aligned with Client (Marcelo) Requirements (~90–95%)
- **Core Authority:** Action-specific `ACT` / `WAIT` / `GET_MORE_EVIDENCE` / `ENGINE_ERROR` (per-action evaluation on same evidence; `WAIT` never authorizes operation).
- **MetroPT-3 Adaptation:** `MetroPT3Adapter` (`~10s / 0.1 Hz` cadence, `DV_eletric` normalization, `Oil_level == 1` normal / `0` low oil, `LPS == 1` restriction), `OperatingContext` (`OFF`, `UNLOADED`, `LOADED`, `STARTUP`, `CONFLICTING`), `15-min (900s)` TTL auto-expiry (`supersedes_decision_id` append-only), and Two-Stage `BL-v2` maturation.
- **Forensic & UI Integrity:** 8-field `DecisionRecord`, 4 timestamps (`event_time`, `documented_time`, `ingestion_time`, `available_time`), `provenance_group` dependency tracking, 64-char SHA-256 chain + 4 tamper modes, fictional identities, and isolated scenarios (`A`, `A2`, `B`, `C`).

---

## 2. Issues & Missing Points (Client Perspective + Industry-Standard Fixes)

| # | Area & Issue Found | Client / User Perspective Impact | Industry-Standard Fix |
| :--- | :--- | :--- | :--- |
| **1** | **Self-Delete on Logged-In Admin (`UserManagementPage.tsx`)**<br>`Delete` button is enabled on `admin@lotew.io`. | Confusing UX: clicking `Delete` on yourself throws an error toast instead of being prevented upfront. | Disable/hide `Delete` when `u.email === currentUser.email` (`admin@lotew.io`) with tooltip `"Primary administrator cannot be deleted"`. Enforce same guard in backend `DELETE /users/{id}`. |
| **2** | **Missing Demo Users in Supabase (`GET /users` = 1 row)**<br>`test_workspace_crud_and_scenarios_b_c` fails (`1 < 4`). | Fresh environment only shows Admin; Yard, Operator, and Insurer users appear missing in directory. | Idempotently seed all 4 role users (`Admin`, `Yard`, `Operator`, `Insurer`) in `reset_to_metropt3.py` & `WorkspaceStore` fallback. |
| **3** | **Insurer Tenant & Unrestricted Equipment in `AddAssetModal.tsx`**<br>Shows `Demo Insurer Co.` (Read-only) in Tenant dropdown; missing **Dataset Profile** selector; hardcodes `'Metro do Porto — Fleet Engineering'`. | Users can mistakenly assign a physical compressor/excavator to an insurance company or mismatched dataset. | Filter out `Read-only` / `Insurance` tenants; add **Dataset Profile** selector (`metropt3` default) that dynamically scopes valid `asset_type` options; read default tenant from `appConstants.ts` / active profile. |
| **4** | **2 Failing `hydraulic_lab` Ingestion Tests (`test_api.py`)**<br>Cycle 1 & 211 return `DISTORTED_OUT_OF_BOUNDS`. | Breaks CI confidence (`29/32`) and multi-dataset portability proof (`A10` / `Appendix B.4`). | Fix `hydraulic_adapter.py` / `evidence_service.py` bounds/fallback check so real UCI Hydraulic Cycle 1 (`DEGRADED_COOLER`) and Cycle 211 (`DEGRADED_LEAK`) pass cleanly. |
| **5** | **Raw MetroPT-3 CSV Missing at `backend/data/metropt`**<br>Startup logs `MetroPT-3 Path: ... (MISSING)`. | Live CSV window ingestion cannot read real MetroPT-3 rows without manual placement. | Place `MetroPT3(AirCompressor).csv` (or curated window slice) in `backend/data/metropt/` and configure path in `.env` / `config.py`. |
| **6** | **UI/UX Polish (`TrendChartSvg.tsx`, Disabled Tooltips, Router Warnings)**<br>Legacy `PS1`/`FS1` fallback strings in `TrendChartSvg.tsx`; disabled buttons lack `title`; React Router v7 future-flag console warnings. | Hydraulic labels could confuse compressor users; disabled buttons look broken without explanation; noisy dev console. | Drive `TrendChartSvg` labels 100% from `chart_config`; add `title` tooltips to all disabled buttons; add plain-English 1-line summary above technical `why_code`; enable React Router v7 `future` flags in `App.tsx`. |

---

## 3. Extra Features Built (Scope Check)
- **Admin/Yard CRUD Modals (`Create tenant`, `Add action standard`, `New claim`):** Not explicitly requested by Marcelo for the MVP, but lightweight and harmless as demo configuration helpers.
- **Rule:** Do **not** expand these into complex workflows (per Marcelo: *"avoid over-engineering / keep scope practical"*). Keep focus on MetroPT-3 action authority, operating context, TTL expiry, `BL-v2`, and causal replay.
