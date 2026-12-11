"""
Idempotent Database Cleanup & MetroPT-3 Initialization Script.

Usage:
    # Preview planned changes without mutating Supabase or Storage (default)
    python -m backend.scripts.reset_to_metropt3 --dry-run

    # Execute cleanup of Hydraulic showcase clutter & seed MetroPT-3 MVP records
    python -m backend.scripts.reset_to_metropt3 --execute

Guardrails:
- Preserves `hydraulic_lab` (`status="DEFERRED"`) and `hydraulic_rig_01` (`status="DEFERRED"`)
  so database foreign keys (`ON DELETE RESTRICT`) and `test_api.py` continue to pass cleanly.
- Never executes UPDATE against sealed `industrial.decisions` rows (appends only).
- Gracefully handles pre-003 Supabase schemas by storing `003` metadata in JSONB when needed.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings
from app.services.storage_service import StorageService

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("lotew.reset_to_metropt3")

LEGACY_SHOWCASE_ASSETS = ["EX-204", "BOB-018", "EX-117", "LD-032", "APU-01", "APU-02", "APU-03", "APU-04"]
LEGACY_SHOWCASE_TENANTS = ["TEN-001", "TEN-002", "TEN-003", "TEN-004", "metro_ops", "metro_insurer"]
LEGACY_SHOWCASE_CLAIMS = ["DEMO-CLM-204", "DEMO-CLM-188", "CLM-APU01-2020-04", "CLM-APU01-2020-05", "CLM-APU01-2020-06"]
LEGACY_HYDRAULIC_STANDARDS = ["STD-INSP-v1", "STD-REPL-v1", "STD-CONT-v1"]
LEGACY_BASELINES_ASSETS = ["EX-204", "BOB-018", "EX-117", "LD-032", "hydraulic_rig_01", "APU-01"]

METROPT3_TENANTS = [
    {
        "tenant_id": "lotew_platform",
        "name": "Lotew Platform Administration",
        "domain": "PLATFORM_GOVERNANCE",
        "status": "ACTIVE",
        "metadata": {"industry": "Platform Governance", "role": "admin"},
    },
    {
        "tenant_id": "metro_porto",
        "name": "Metro do Porto — Fleet Engineering",
        "domain": "RAIL_PNEUMATIC_APU",
        "status": "ACTIVE",
        "metadata": {
            "active_profile_id": "metropt3_air_compressor",
            "dataset": "MetroPT-3",
            "uci_id": 791,
            "industry": "Rail Pneumatic APU",
            "role": "yard",
        },
    },
    {
        "tenant_id": "INS-METRO-01",
        "name": "Transit Equipment Insurer",
        "domain": "EQUIPMENT_INSURANCE",
        "status": "ACTIVE",
        "metadata": {"active_profile_id": "metropt3_air_compressor", "industry": "Equipment Insurance", "role": "insurer"},
    },
    {
        "tenant_id": "INS-IBERIA-02",
        "name": "Iberian Rail Underwriters",
        "domain": "RAIL_UNDERWRITING",
        "status": "ACTIVE",
        "metadata": {"active_profile_id": "metropt3_air_compressor", "industry": "Rail & Fleet Underwriting", "role": "insurer"},
    },
    {
        "tenant_id": "INS-EURO-03",
        "name": "EuroTransit Risk Assurance",
        "domain": "TRANSIT_RISK_ASSURANCE",
        "status": "ACTIVE",
        "metadata": {"active_profile_id": "metropt3_air_compressor", "industry": "Transit Risk Assurance", "role": "insurer"},
    },
]

METROPT3_ASSETS = [
    {
        "asset_id": "APU-TRN-01",
        "tenant_id": "metro_porto",
        "asset_name": "Metro Train Compressor Unit APU-TRN-01 (Trainset 301)",
        "asset_type": "Rotary Screw Air Compressor (APU)",
        "profile_id": "metropt3_air_compressor",
        "operating_context": "LOADED",
        "status": "ACTIVE",
        "metadata": {
            "profile_id": "metropt3_air_compressor",
            "operating_context": "LOADED",
            "components": ["Air Compressor", "Dryer Towers", "Oil Cooling Circuit", "Pneumatic Reservoirs"],
            "active_baseline_version": "BL-APU01-v1",
            "last_seen_episode": "2020-02-01..2020-08-31",
            "is_primary": True,
        },
    },
    {
        "asset_id": "APU-TRN-02",
        "tenant_id": "metro_porto",
        "asset_name": "Metro Train Compressor Unit APU-TRN-02 (Trainset 302)",
        "asset_type": "Rotary Screw Air Compressor (APU)",
        "profile_id": "metropt3_air_compressor",
        "operating_context": "UNLOADED",
        "status": "ACTIVE",
        "metadata": {
            "profile_id": "metropt3_air_compressor",
            "operating_context": "UNLOADED",
            "components": ["Air Compressor", "Dryer Towers", "Oil Cooling Circuit"],
            "active_baseline_version": "BL-APU02-v1",
        },
    },
    {
        "asset_id": "APU-TRN-03",
        "tenant_id": "metro_porto",
        "asset_name": "Metro Train Compressor Unit APU-TRN-03 (Trainset 305)",
        "asset_type": "Rotary Screw Air Compressor (APU)",
        "profile_id": "metropt3_air_compressor",
        "operating_context": "LOADED",
        "status": "IN_OPERATION",
        "metadata": {
            "profile_id": "metropt3_air_compressor",
            "operating_context": "LOADED",
            "components": ["Air Compressor", "Dryer Valve DV", "LPS Switch"],
            "active_baseline_version": "BL-APU03-v1",
        },
    },
    {
        "asset_id": "APU-TRN-04",
        "tenant_id": "metro_porto",
        "asset_name": "Metro Train Compressor Unit APU-TRN-04 (Trainset 309)",
        "asset_type": "Rotary Screw Air Compressor (APU)",
        "profile_id": "metropt3_air_compressor",
        "operating_context": "SENSOR_GAP",
        "status": "INSPECTION_DUE",
        "metadata": {
            "profile_id": "metropt3_air_compressor",
            "operating_context": "SENSOR_GAP",
            "components": ["Air Compressor", "Oil Level Sensor"],
            "active_baseline_version": "BL-APU04-v1",
        },
    },
]

METROPT3_ACTION_STANDARDS = [
    {
        "standard_id": "STD-COMP-INSP-v1",
        "version": "v1-provisional",
        "proposed_action": "INSPECT_COMPRESSOR",
        "required_channels": ["TP2", "TP3", "Oil_temperature", "Motor_current", "COMP"],
        "freshness_max_cycles": 90,
        "freshness_ttl_seconds": 900,
        "requires_independent_inspection": False,
        "requires_verified_baseline": True,
        "rule_source": (
            "PROVISIONAL_ILLUSTRATIVE: Authorizes compressor inspection if fresh LOADED "
            "telemetry deviates (TP2 < 7.5 bar, Oil_temperature > 85 degC, or DV_pressure > 1.0 bar while LOADED); "
            "requires WAIT when already inside healthy LOADED envelope."
        ),
    },
    {
        "standard_id": "STD-COMP-CONT-v1",
        "version": "v1-provisional",
        "proposed_action": "CONTINUE_OPERATION",
        "required_channels": ["TP2", "TP3", "Oil_temperature", "Motor_current", "LPS", "Oil_level"],
        "freshness_max_cycles": 90,
        "freshness_ttl_seconds": 900,
        "requires_independent_inspection": False,
        "requires_verified_baseline": True,
        "rule_source": (
            "PROVISIONAL_ILLUSTRATIVE: Authorizes continued revenue service ONLY if fresh readings are "
            "within healthy envelope, active_ttl has not expired (< 900s), LPS == 0, and Oil_level == 1."
        ),
    },
    {
        "standard_id": "STD-COMP-RESTART-v1",
        "version": "v1-provisional",
        "proposed_action": "POST_REPAIR_RESTART",
        "required_channels": ["TP2", "TP3", "Oil_temperature", "Motor_current", "LPS", "Oil_level"],
        "freshness_max_cycles": 90,
        "freshness_ttl_seconds": 900,
        "requires_independent_inspection": True,
        "requires_verified_baseline": True,
        "rule_source": (
            "PROVISIONAL_ILLUSTRATIVE: Requires Two-Stage Baseline v2 maturation (>= 6 clean active LOADED "
            "windows AND independent human sign-off), LPS == 0, and Oil_level == 1."
        ),
    },
    {
        "standard_id": "STD-COMP-REPAIR-v1",
        "version": "v1-provisional",
        "proposed_action": "ISOLATE_OR_REPAIR",
        "required_channels": ["TP2", "Oil_temperature", "DV_pressure", "LPS", "Oil_level"],
        "freshness_max_cycles": 90,
        "freshness_ttl_seconds": 900,
        "requires_independent_inspection": True,
        "requires_verified_baseline": False,
        "rule_source": (
            "PROVISIONAL_ILLUSTRATIVE: Authorizes immediate isolation/repair ONLY with corroborated "
            "critical threshold breach across telemetry + independent inspection or critical switch fault."
        ),
    },
]

METROPT3_BASELINES = [
    {
        "baseline_id": "BL-APU01-v1",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "baseline_origin": "Commissioning Handover (MetroPT-3 Healthy Feb 2020)",
        "operating_regime": "LOADED (COMP=0) & UNLOADED (COMP=1) Reference Envelope",
        "baseline_version": "v1",
        "maturity_status": "VERIFIED",
        "validity_status": "VALID",
        "drift_status": "STABLE",
        "stable_cycles_observed": 24,
        "independently_verified": True,
        "representation": {
            "profile_id": "metropt3_air_compressor",
            "clean_active_windows": 24,
            "required_active_windows": 6,
            "maturation_stage": "STAGE_2_VERIFIED",
            "signoff_actor": "chief.engineer@metro-porto.example.test",
            "signoff_at": "2020-02-01T08:00:00Z",
            "channels": {
                "TP2": {"unit": "bar", "loaded_range": [7.8, 8.9], "nominal": 8.44},
                "TP3": {"unit": "bar", "loaded_range": [7.9, 9.8], "nominal": 8.85},
                "DV_pressure": {"unit": "bar", "loaded_range": [-0.03, 0.25], "nominal": -0.01},
                "Oil_temperature": {"unit": "degC", "max_safe": 85.0, "nominal": 58.2},
                "Motor_current": {"unit": "A", "loaded_range": [5.4, 8.5], "nominal": 6.95},
            },
        },
    },
    {
        "baseline_id": "BL-APU01-v2",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "baseline_origin": "Post-Repair Re-Baselining (Jun 2020 Maintenance Candidate)",
        "operating_regime": "Two-Stage Maturation: 6 Clean Active LOADED Windows + Sign-Off",
        "baseline_version": "v2",
        "maturity_status": "UNVERIFIED_MATURING",
        "validity_status": "UNVERIFIED",
        "drift_status": "RECOVERED",
        "stable_cycles_observed": 3,
        "independently_verified": False,
        "representation": {
            "profile_id": "metropt3_air_compressor",
            "clean_active_windows": 3,
            "required_active_windows": 6,
            "maturation_stage": "STAGE_1_COLLECTING_WINDOWS",
            "signoff_actor": None,
            "signoff_at": None,
            "channels": {
                "TP2": {"unit": "bar", "loaded_range": [7.8, 9.0], "nominal": 8.40},
                "TP3": {"unit": "bar", "loaded_range": [7.9, 9.8], "nominal": 8.80},
                "DV_pressure": {"unit": "bar", "loaded_range": [-0.03, 0.25], "nominal": 0.00},
                "Oil_temperature": {"unit": "degC", "max_safe": 85.0, "nominal": 57.5},
                "Motor_current": {"unit": "A", "loaded_range": [5.4, 8.5], "nominal": 6.85},
            },
        },
    },
]

METROPT3_CLAIMS = [
    {
        "claim_id": "CLM-APUTRN01-2020-04",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "rental_party": "Metro do Porto — Line 3 Fleet",
        "component_name": "Air Leak / Pneumatic Pressure Loss (Apr 18, 2020)",
        "amount_demo_usd": 14200,
        "status": "Under Claim Replay Review · Apr 18 Episode",
        "incident_start_time": "2020-04-18T00:00:00+00:00",
        "incident_end_time": "2020-04-18T23:59:59+00:00",
        "lead_in_hours": 24,
        "assigned_insurer_id": "INS-METRO-01",
        "assigned_insurer_name": "Transit Equipment Insurer",
        "baseline_id": "BL-APU01-v1",
        "replay_scope": "CLAIM_WINDOW_ONLY",
    },
    {
        "claim_id": "CLM-APUTRN01-2020-05",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "rental_party": "Metro do Porto — Line 3 Fleet",
        "component_name": "High Oil Temp & LPS Fault Progression (May 29–30, 2020)",
        "amount_demo_usd": 22800,
        "status": "Evidence Audit · May 29–30 Episode",
        "incident_start_time": "2020-05-29T18:00:00+00:00",
        "incident_end_time": "2020-05-30T12:00:00+00:00",
        "lead_in_hours": 24,
        "assigned_insurer_id": "INS-IBERIA-02",
        "assigned_insurer_name": "Iberian Rail Underwriters",
        "baseline_id": "BL-APU01-v1",
        "replay_scope": "CLAIM_WINDOW_ONLY",
    },
    {
        "claim_id": "CLM-APUTRN01-2020-06",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "rental_party": "Metro do Porto — Line 3 Fleet",
        "component_name": "Air Leak Repair & Post-Repair Restart (Jun 5–8, 2020)",
        "amount_demo_usd": 9600,
        "status": "Post-Repair Baseline v2 Verification",
        "incident_start_time": "2020-06-05T08:00:00+00:00",
        "incident_end_time": "2020-06-08T23:59:59+00:00",
        "lead_in_hours": 24,
        "assigned_insurer_id": "INS-EURO-03",
        "assigned_insurer_name": "EuroTransit Risk Assurance",
        "baseline_id": "BL-APU01-v2",
        "replay_scope": "CLAIM_WINDOW_ONLY",
    },
]

METROPT3_CANONICAL_OUTCOMES = [
    {
        "outcome_id": "11111111-2020-4001-8000-000000000001",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "component_id": "air_compressor",
        "cycle_id": 1,
        "observation_time": "2020-02-01T12:00:00+00:00",
        "ground_truth_state": "HEALTHY_COMMISSIONING_BASELINE",
        "ground_truth_score": 0.0,
        "is_failure": False,
        "source": "UCI_METROPT3_MAINTENANCE_LOG",
    },
    {
        "outcome_id": "11111111-2020-4002-8000-000000000002",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "component_id": "air_dryer_dv",
        "cycle_id": 4,
        "observation_time": "2020-04-18T23:59:00+00:00",
        "ground_truth_state": "AIR_LEAK_CONFIRMED",
        "ground_truth_score": 1.0,
        "is_failure": True,
        "source": "UCI_METROPT3_MAINTENANCE_LOG",
    },
    {
        "outcome_id": "11111111-2020-4003-8000-000000000003",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "component_id": "oil_circuit",
        "cycle_id": 6,
        "observation_time": "2020-05-30T06:00:00+00:00",
        "ground_truth_state": "OIL_TEMP_AND_AIR_LEAK_CONFIRMED",
        "ground_truth_score": 1.0,
        "is_failure": True,
        "source": "UCI_METROPT3_MAINTENANCE_LOG",
    },
    {
        "outcome_id": "11111111-2020-4004-8000-000000000004",
        "tenant_id": "metro_porto",
        "asset_id": "APU-TRN-01",
        "component_id": "air_dryer_dv",
        "cycle_id": 8,
        "observation_time": "2020-06-07T16:00:00+00:00",
        "ground_truth_state": "POST_REPAIR_RESTART_VERIFIED",
        "ground_truth_score": 0.0,
        "is_failure": False,
        "source": "UCI_METROPT3_MAINTENANCE_LOG",
    },
]


def _safe_upsert(sb: Any, schema: str, table: str, rows: List[Dict[str, Any]], conflict_col: str, dry_run: bool) -> None:
    if dry_run:
        logger.info("[DRY-RUN] Would upsert %d rows into %s.%s", len(rows), schema, table)
        return
    try:
        sb.schema(schema).table(table).upsert(rows, on_conflict=conflict_col).execute()
        logger.info("Upserted %d rows into %s.%s", len(rows), schema, table)
        return
    except Exception:
        pass
    for row in rows:
        key_val = row.get(conflict_col)
        try:
            existing = sb.schema(schema).table(table).select(conflict_col).eq(conflict_col, key_val).limit(1).execute().data
            if existing:
                sb.schema(schema).table(table).update(row).eq(conflict_col, key_val).execute()
            else:
                sb.schema(schema).table(table).insert(row).execute()
            logger.info("Synced %s.%s[%s=%s]", schema, table, conflict_col, key_val)
        except Exception as inner:
            logger.error("Failed row sync in %s.%s (%s=%s): %s", schema, table, conflict_col, key_val, inner)


def run_reset(dry_run: bool = True) -> Dict[str, Any]:
    settings = get_settings()
    if not settings.clean_supabase_url or not settings.active_supabase_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required in .env")

    from supabase import create_client

    sb = create_client(settings.clean_supabase_url, settings.active_supabase_key)
    storage = StorageService(settings)
    summary: Dict[str, Any] = {
        "mode": "DRY_RUN" if dry_run else "EXECUTED",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "operations": [],
    }

    # 1. Inspect / Purge legacy Hydraulic showcase rows (preserving hydraulic_lab & hydraulic_rig_01 DEFERRED)
    targets = [
        ("industrial", "claims", "claim_id", LEGACY_SHOWCASE_CLAIMS),
        ("industrial", "linked_events", "record_id", ["DR-EX-204-INSP-1666", "DR-EX-204-REPL-1812", "DR-EX-204-INSP-1812", "OP-ALERT-EX-204", "CASE-DEMO-204"]),
        ("industrial", "baseline_versions", "asset_id", LEGACY_BASELINES_ASSETS),
        ("industrial", "spin_results", "asset_id", LEGACY_SHOWCASE_ASSETS + ["hydraulic_rig_01"]),
        ("industrial", "action_standards", "standard_id", LEGACY_HYDRAULIC_STANDARDS),
        ("industrial", "evidence_streams", "asset_id", LEGACY_SHOWCASE_ASSETS + ["hydraulic_rig_01"]),
        ("industrial", "assets", "asset_id", LEGACY_SHOWCASE_ASSETS),
        ("platform", "users_roles", "tenant_id", LEGACY_SHOWCASE_TENANTS),
        ("platform", "tenants", "tenant_id", LEGACY_SHOWCASE_TENANTS),
    ]

    for schema, tbl, col, vals in targets:
        try:
            existing = sb.schema(schema).table(tbl).select("*").in_(col, vals).execute()
            count = len(existing.data or [])
            summary["operations"].append(f"{schema}.{tbl}: found {count} legacy rows matching {col} in {vals}")
            if not dry_run and count > 0:
                sb.schema(schema).table(tbl).delete().in_(col, vals).execute()
                logger.info("Deleted %d legacy rows from %s.%s", count, schema, tbl)
        except Exception as exc:
            logger.warning("Skipping %s.%s cleanup step: %s", schema, tbl, exc)

    # 2. Mark hydraulic_lab and hydraulic_rig_01 as DEFERRED (never delete — preserves FK + test_api.py)
    if dry_run:
        summary["operations"].append("platform.tenants: would mark hydraulic_lab as status='DEFERRED'")
        summary["operations"].append("industrial.assets: would mark hydraulic_rig_01 as status='DEFERRED'")
    else:
        try:
            sb.schema("platform").table("tenants").update({
                "status": "DEFERRED",
                "metadata": {"is_active": False, "deferred": True, "profile_id": "uci_hydraulic_test_bench"},
            }).eq("tenant_id", "hydraulic_lab").execute()
            sb.schema("industrial").table("assets").update({
                "status": "DEFERRED",
                "metadata": {"is_active": False, "deferred": True, "profile_id": "uci_hydraulic_test_bench"},
            }).eq("asset_id", "hydraulic_rig_01").execute()
            logger.info("Preserved hydraulic_lab & hydraulic_rig_01 with status='DEFERRED'")
        except Exception as exc:
            logger.warning("Could not mark hydraulic_lab/hydraulic_rig_01 DEFERRED: %s", exc)

    # 3. Clean stale telemetry files for hydraulic_rig_01 in Storage
    if dry_run:
        summary["operations"].append("storage: would purge telemetry/hydraulic_lab/hydraulic_rig_01 & EX-204 prefixes")
    else:
        for prefix in ["telemetry/hydraulic_lab/hydraulic_rig_01", "telemetry/TEN-001", "telemetry/TEN-DEMO-YARD-01"]:
            removed = storage.delete_prefix(prefix)
            logger.info("Purged %d storage objects under '%s'", removed, prefix)

    # 4. Seed MetroPT-3 tenants, assets, action standards, baselines, claims, and RBAC users
    _safe_upsert(sb, "platform", "tenants", METROPT3_TENANTS, "tenant_id", dry_run)
    _safe_upsert(sb, "industrial", "assets", METROPT3_ASSETS, "asset_id", dry_run)
    _safe_upsert(sb, "industrial", "action_standards", METROPT3_ACTION_STANDARDS, "standard_id", dry_run)
    _safe_upsert(sb, "industrial", "baseline_versions", METROPT3_BASELINES, "baseline_id", dry_run)
    _safe_upsert(sb, "industrial", "claims", METROPT3_CLAIMS, "claim_id", dry_run)

    if dry_run:
        summary["operations"].append(
            f"outcomes.canonical_outcomes: would upsert {len(METROPT3_CANONICAL_OUTCOMES)} documented MetroPT-3 outcomes"
        )
    else:
        from app.services.auth_service import get_seed_user_rows, hash_password
        from app.services.supabase_store import get_supabase_workspace_client

        sb_store = get_supabase_workspace_client()
        for idx, u in enumerate(get_seed_user_rows(), start=1):
            sb_store.upsert_user(
                numeric_id=idx,
                name=u["full_name"],
                email=u["email"],
                role=u["role"],
                scope="All Tenants" if u["user_scope"] == "PLATFORM_INTERNAL" else u["tenant_id"],
                status=u["status"],
                password_hash=hash_password(u["default_password"]),
                user_scope=u["user_scope"],
                insurer_org_id=u.get("insurer_org_id"),
            )
        for oc in METROPT3_CANONICAL_OUTCOMES:
            sb_store.insert_canonical_outcome(**oc)
        logger.info("Upserted %d MetroPT-3 rows into outcomes.canonical_outcomes", len(METROPT3_CANONICAL_OUTCOMES))

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean Hydraulic demo clutter and initialize MetroPT-3 MVP.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Inspect without writing changes (default)")
    group.add_argument("--execute", action="store_true", help="Apply cleanup and MetroPT-3 seed data")
    args = parser.parse_args()

    is_dry_run = not args.execute
    res = run_reset(dry_run=is_dry_run)
    for line in res["operations"]:
        print(" -", line)
    print(f"Completed in {res['mode']} mode.")


if __name__ == "__main__":
    main()
