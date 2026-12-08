"""
Append-Only Automatic TTL Expiry Sweeper Service (MetroPT-3 MVP).

Checks active ACT decisions whose `expires_at < now`.
Guardrail #1 (A09 Immutability):
  NEVER issues an UPDATE on sealed `industrial.decisions` rows.
  Instead, idempotently appends a new sealed `GET_MORE_EVIDENCE` row
  with `supersedes_decision_id = expired_record.record_id`.
Guardrail #3:
  Background periodic loop is gated behind `Settings.ENABLE_TTL_SWEEPER` (default False)
  so pytest and idle dev runs do not continuously write rows into Supabase.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from typing import TYPE_CHECKING, Any, List, Optional

from ..models.authority import AuthorityVerdict, DecisionRecord8Field
from ..models.replay import ExpiryStatusResponse
from .authority_engine import compute_decision_hashes, extract_canonical_hash_payload

if TYPE_CHECKING:
    from .industrial_pipeline import IndustrialPipelineService

logger = logging.getLogger("lotew.industrial.ttl_sweeper")


def find_superseded_record_id(records: List[DecisionRecord8Field], original_record_id: str) -> Optional[str]:
    for r in records:
        if r.supersedes_decision_id == original_record_id:
            return r.record_id
    return None


def sweep_expired_decisions_once(
    pipeline: "IndustrialPipelineService",
    now: Optional[datetime] = None,
    ttl_seconds: int = 900,
) -> List[DecisionRecord8Field]:
    """
    Scans `pipeline.sealed_records` (Dict[str, DecisionRecord8Field]) and appends
    one append-only `GET_MORE_EVIDENCE` superseding record for each expired `ACT`
    record not yet superseded. Idempotent across repeated calls.
    """
    check_time = now or datetime.now(timezone.utc)
    records = list(pipeline.sealed_records.values())
    already_superseded = {
        r.supersedes_decision_id for r in records if r.supersedes_decision_id
    }

    # Only examine the latest record per (tenant_id, asset_id, proposed_action)
    latest_by_scope: dict[tuple[str, str, str], DecisionRecord8Field] = {}
    for rec in records:
        scope = (rec.tenant_id, rec.asset_id, rec.proposed_action)
        latest_by_scope[scope] = rec

    appended: List[DecisionRecord8Field] = []
    for rec in list(latest_by_scope.values()):
        if rec.verdict != AuthorityVerdict.ACT:
            continue
        if rec.record_id in already_superseded:
            continue
        if rec.expires_at is None:
            continue

        exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
        if exp >= check_time:
            continue

        elapsed = int((check_time - exp).total_seconds()) + ttl_seconds
        prev_hash = getattr(pipeline, "_last_block_hash", pipeline.authority_engine.genesis_hash)
        next_idx = getattr(pipeline, "_next_block_index", len(pipeline.sealed_records) + 1)
        new_id = f"DR-{rec.asset_id}-EXPIRED-{next_idx}"

        expired_rec = DecisionRecord8Field(
            record_id=new_id,
            tenant_id=rec.tenant_id,
            asset_id=rec.asset_id,
            cutoff_cycle=rec.cutoff_cycle,
            evaluated_at=check_time,
            proposed_action=rec.proposed_action,
            evidence_available=[
                f"Prior ACT authorization {rec.record_id} expired at {exp.isoformat()}",
                f"No fresh telemetry received within {ttl_seconds}s TTL window",
            ],
            missing_evidence=[
                f"FRESH_TELEMETRY_WINDOW (authority lapsed {elapsed}s after prior observation)"
            ],
            required_standard=rec.required_standard,
            verdict=AuthorityVerdict.GET_MORE_EVIDENCE,
            rationale=(
                f"Automatic TTL expiry (PROVISIONAL_ILLUSTRATIVE {ttl_seconds}s limit elapsed without "
                f"fresh telemetry). Prior ACT record {rec.record_id} is superseded append-only by {new_id}."
            ),
            decision_owner=rec.decision_owner,
            later_outcome="TTL_EXPIRED_NO_FRESH_TELEMETRY",
            what_would_change_this="Ingest fresh LOADED telemetry window with LPS=0 and Oil_level=1.",
            does_not_authorize_operation=True,
            independent_sources_count=0,
            excluded_fault_channels=[],
            profile_id=rec.profile_id,
            operating_context="SENSOR_GAP",
            expires_at=None,
            supersedes_decision_id=rec.record_id,
            superseded_by_expiry=False,
            provisional_status=rec.provisional_status,
            canonical_data_sha256="",
            previous_hash=prev_hash,
            block_hash="",
            block_index=next_idx,
        )
        c_sha, b_hash = compute_decision_hashes(extract_canonical_hash_payload(expired_rec), prev_hash)
        expired_rec.canonical_data_sha256 = c_sha
        expired_rec.block_hash = b_hash

        pipeline.sealed_records[expired_rec.record_id] = expired_rec
        pipeline._last_block_hash = expired_rec.block_hash
        pipeline._next_block_index = next_idx + 1
        if hasattr(pipeline, "_persist_decision_safe"):
            pipeline._persist_decision_safe(expired_rec)
        already_superseded.add(rec.record_id)
        appended.append(expired_rec)
        logger.info("Appended TTL expiry GET_MORE_EVIDENCE %s superseding %s", new_id, rec.record_id)

    return appended


def compute_asset_expiry_status(
    pipeline: "IndustrialPipelineService",
    asset_id: str,
    now: Optional[datetime] = None,
    ttl_seconds: int = 900,
    sweeper_enabled: bool = False,
) -> ExpiryStatusResponse:
    check_time = now or datetime.now(timezone.utc)
    asset_records = [r for r in pipeline.sealed_records.values() if r.asset_id == asset_id]
    if not asset_records:
        return ExpiryStatusResponse(
            asset_id=asset_id,
            checked_at=check_time,
            ttl_seconds=ttl_seconds,
            sweeper_enabled=sweeper_enabled,
        )

    # Prefer the most recent ACT or expiry-superseding record for this asset
    ttl_relevant = [
        r for r in asset_records
        if r.verdict == AuthorityVerdict.ACT or r.supersedes_decision_id is not None
    ]
    latest = ttl_relevant[-1] if ttl_relevant else asset_records[-1]
    sup_id = find_superseded_record_id(asset_records, latest.record_id)
    exp = latest.expires_at
    if exp and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)

    is_expired = False
    remaining: Optional[int] = None
    if (latest.verdict == AuthorityVerdict.GET_MORE_EVIDENCE and latest.supersedes_decision_id) or sup_id:
        is_expired = True
        remaining = 0
    elif exp is not None:
        diff = int((exp - check_time).total_seconds())
        remaining = max(0, diff)
        is_expired = diff <= 0

    return ExpiryStatusResponse(
        asset_id=asset_id,
        checked_at=check_time,
        ttl_seconds=ttl_seconds,
        last_telemetry_at=latest.evaluated_at,
        active_decision_id=latest.record_id,
        active_verdict=AuthorityVerdict.GET_MORE_EVIDENCE.value if is_expired else latest.verdict.value,
        expires_at=exp,
        remaining_seconds=remaining,
        is_expired=is_expired,
        superseded_by_decision_id=sup_id,
        sweeper_enabled=sweeper_enabled,
    )


async def run_ttl_sweeper_loop(
    pipeline: "IndustrialPipelineService",
    interval_seconds: int = 30,
) -> None:
    """Asyncio background loop; cancelled cleanly on FastAPI shutdown."""
    logger.info("Starting TTL expiry sweeper loop (interval=%ss)", interval_seconds)
    try:
        while True:
            try:
                sweep_expired_decisions_once(pipeline)
            except Exception as exc:
                logger.warning("TTL sweeper iteration error: %s", exc)
            await asyncio.sleep(interval_seconds)
    except asyncio.CancelledError:
        logger.info("TTL expiry sweeper loop stopped cleanly.")
