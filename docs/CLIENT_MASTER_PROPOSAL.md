# ⚖️ Lotew Industrial Assurance: Commercial Proposal & Product Blueprint
**Document:** Official Client & Stakeholder Master Proposal (Realigned — December 2026)  
**Product Core:** Action-Specific Evidentiary Authority (`ACT` / `WAIT` / `GET MORE EVIDENCE`)  
**Scope:** Prospective Operational Decision Support & Retrospective Replay  
**Target Market:** Heavy Equipment Fleet Operators, Rental Yards, Dealership Service Centers, Equipment Insurers  
**Compliance & Engineering Standards:** ISO 13374 (Condition Monitoring), AEMP 2.0 / ISO 15143-3 (Telematics), RFC 8785 (Canonical JSON)

---

## 1. Executive Context & Product Purpose

### 1.1 The Core Principle: Prediction Is Not Permission to Act
Monitoring systems, anomaly detectors, and predictive models estimate **what may be happening** to a machine. Lotew answers a fundamentally different operational and legal question:
> **"Does the evidence available strictly up to time $T$ justify this specific proposed action under an agreed, versioned Action Standard?"**

Lotew operates **alongside** existing monitoring, telematics, and safety controls — never replacing independent safety interlocks or issuing machine-stop commands.

### 1.2 Dual Commercial Value: Operations & Insurance
* **Before a Failure (Operational Workspace):** Evaluates whether current hydraulic evidence justifies `Inspection` (`ACT`), `Replacement` (`GET MORE EVIDENCE` if independent inspection is missing), or `Operation Continue` (`WAIT` — which never authorizes continued operation).
* **After a Loss (Retrospective Replay):** Enables an insurer or reviewer to inspect exactly what was knowable at cutoff $T$ (`available_time <= T`), what Lotew evaluated for each action, what the operator actually decided, and whether execution/outcomes were confirmed later — **without Lotew deciding insurance claims or contractual breaches**.

---

## 2. The 4-Tier Commercial Access & Role Separation (Demonstration Identities)

| Role | Demo Identity | Workspace Focus | Key Capabilities |
| :--- | :--- | :--- | :--- |
| **👑 1. Lotew Platform Admin** | `admin@lotew.io` | Platform Supervision | Multi-tenant directory, dataset scope (`UCI Hydraulic` active pilot; `SCANIA`, `MetroPT-3`, `Petrobras 3W` deferred), asset registry, versioned `ActionStandards`, user management. |
| **🏗️ 2. Rental Yard Manager** | `Demo Rental Yard` (`manager@yard.example.test`) | Asset Owner Workspace | Fleet tracking (`EX-204`, `BOB-018`), **Recorded Handover Measurements** (Cycle 1665 — showing observed readings & conditions, not a whole-machine health certification), damage claim submissions, decision records. |
| **👷 3. Fleet Operator** | `Demo Contractor Ltd` (`operator@contractor.example.test`) | Job-Site Operations | Live telemetry waveform & channel grid, **one evaluation per proposed action**, 4-part alert separation (Observed / Lotew Verdict / Operator Decision / Confirmed Execution & Outcome), engine-failure safe state (`EVALUATION UNAVAILABLE`). |
| **🛡️ 4. Insurer Reviewer** | `Demo Insurer Co.` (`claims@insurer.example.test`) | Read-Only Evidence Review | Retrospective replay across isolated scenarios (`Scenario A` vs `Scenario A2` vs `Scenario B` vs `Scenario C`), separate **Insurer's Own Note** (outside Lotew Core), 8-field Decision Record export, and SHA-256 chain & tamper verification. |

---

## 3. Action-Specific 3-Way Authority Model (`ACT` / `WAIT` / `GET MORE EVIDENCE`)

On the **same evidence** (e.g., illustrative Cycle `1811`: `PS1 = 145.0 bar`, `FS1 = 17.5 L/min`, `TS1 = 37.5 °C`, `VS1 = 0.75 mm/s` via single gateway `HC-01`), Lotew evaluates each proposed action against its own versioned standard:

1. **`Inspection` (`STD-INSP-v1`) → `ACT`:**
   * A fresh, qualified pressure deviation (`PS1 < 150.0 bar`) satisfies the inspection standard.
2. **`Replacement` (`STD-REPL-v1`) → `GET MORE EVIDENCE`:**
   * Requires sustained degradation **plus** an independent physical inspection (`distinct provenance_group`). Four agreeing sensors behind one gateway (`HC-01`) count as **one source**, and a high descriptive `state_confidence` cannot substitute for the missing inspection.
3. **`Operation Continue` (`STD-CONT-v1`) → `WAIT`:**
   * Fresh evidence shows deviation outside the reference band; continuing operation is not justified. **`WAIT` does not authorize continued operation** and is not a machine-control stop command.
4. **Technical Failure → `ENGINE_ERROR` / `EVALUATION UNAVAILABLE`:**
   * If the evaluation engine fails, Lotew never fabricates `ACT`.

---

## 4. 8-Stage Backend Pipeline & Cryptographic Integrity

Implemented in `lotew_industrial/backend` (Python FastAPI + Polars + Pydantic, **23/23 pytest passing**):

1. **Quality Gate (`A02`):** Drops malformed/non-monotonic requests at the gateway (`HTTP 400`/`422`, zero DB write); routes PLC disconnect codes (`-999.0`, `9999.0`, `-32768.0`, `NaN`/`Inf`) to `rejected_artifacts` while preserving usable channels (`FS1`, `TS1`); detects idempotent retries (`200`) vs conflicting duplicates (`409`).
2. **Cleanup & Raw Transition Survival (`A04`):** Preserves `raw_deltas` and plausible abrupt drops with explicit uncertainty rather than discarding them.
3. **Append-Only Backbone & Baseline Validity (`A03`):** Maintains `prev_event_id` linked events and `TransitionRecord` deltas. Stability alone (e.g., 10 clean cycles) remains `UNVERIFIED_STABILITY` with `drift_status = "UNKNOWN"` until independently verified; repairs trigger `REVIEW_REQUIRED`.
4. **Industrial SPIN (`A04`/`A05`):** Runs 4 evaluators (`Integrity`, `TransitionPlausibility`, `TemporalConsistency`, `CrossSourceConsistency` with `provenance_group` tracking) to produce descriptive state (`STABLE`, `STRAIN_LIKE`, `VOLATILE`, `INCONSISTENT`, `INSUFFICIENT_EVIDENCE`).
5. **Authority & 8-Field Decision Record (`A06`–`A09`):**
   * Retains all 8 semantic fields: `proposed_action`, `evidence_available`, `missing_evidence`, `required_standard`, `verdict`, `rationale`, `decision_owner` (separating Lotew evaluator from operational owner), and `later_outcome` (`UNKNOWN` initially; appended as linked events without mutating the sealed digest).
   * Sealed with RFC 8785-style canonical JSON + 64-character SHA-256 chain (`POST /api/v1/industrial/records/verify` + standalone `verify_chain.py`). A matching hash proves the record was not altered — not that the underlying evidence is true or that any party is legally liable.

---

## 5. Demonstration Walkthrough (Simulated Demo Data)

1. **Rental Yard (`Recorded Handover Measurements`):** Inspect `EX-204` at illustrative Cycle `1665` (`PS1 155.0 bar`, `FS1 19.2 L/min`, `TS1 34.0 °C`) — recorded measurements supporting handover scope, not a whole-machine health certification.
2. **Fleet Operator (`Live Fleet`):** View `EX-204` at Cycle `1811`: `Inspection = ACT`, `Replacement = GET MORE EVIDENCE`, `Operation Continue = WAIT`. Adding a simulated independent inspection issues **new** evaluations at Cycle `1812` while keeping earlier records as superseded.
3. **Insurer Reviewer (`Claim Replay`):** Scrub the monotonic illustrative timeline (`1665 → 1811 → 1826`) across immutable `Scenario A` (alert dismissed) and `Scenario A2` (service requested). Verify that live operator clicks never mutate issued historical evaluations, and test 1-byte tamper detection on `Verify Integrity`.
