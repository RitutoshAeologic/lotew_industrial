"""
Self-Serve Dynamic CSV Onboarding Adapter.
Inspects arbitrary industrial CSV files, infers column types & sampling cadence,
aggregates rows into time-aligned operational windows, writes ZSTD Parquet slices,
and persists canonical JSON summaries into industrial.evidence_streams.
"""

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import statistics
from typing import Any, Dict, List, Optional
from uuid import uuid4

import polars as pl

from ..services.dataset_profile_service import ChannelSpec, DatasetProfile, WindowConfig
from ..services.storage_service import StorageService
from ..services.supabase_store import get_supabase_workspace_client


def _parse_iso_timestamp(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    s = str(val).strip()
    if not s:
        return None
    # Numeric epoch seconds or milliseconds
    try:
        num = float(s)
        if num > 1e12:
            num = num / 1000.0
        return datetime.fromtimestamp(num, tz=timezone.utc)
    except ValueError:
        pass
    s_norm = s.replace("Z", "+00:00")
    for candidate in (s_norm, s_norm.replace(" ", "T")):
        try:
            dt = datetime.fromisoformat(candidate)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%d-%m-%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def preview_csv_bytes(raw_bytes: bytes, filename: str = "upload.csv", sample_limit: int = 8) -> Dict[str, Any]:
    """Parses uploaded CSV bytes and detects columns, numeric types, timestamp column, and median interval."""
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    columns = list(reader.fieldnames or [])
    if not columns:
        raise ValueError("Uploaded CSV contains no header columns.")

    rows: List[Dict[str, str]] = []
    for idx, r in enumerate(reader):
        rows.append({k: (v if v is not None else "") for k, v in r.items() if k is not None})
        if idx >= 2000:
            break

    inferred_types: Dict[str, str] = {}
    detected_timestamp_col: Optional[str] = None
    for col in columns:
        non_empty = [r.get(col, "").strip() for r in rows[:50] if r.get(col, "").strip() != ""]
        if not non_empty:
            inferred_types[col] = "string"
            continue
        ts_hits = sum(1 for v in non_empty[:10] if _parse_iso_timestamp(v) is not None and not v.replace(".", "", 1).replace("-", "", 1).isdigit())
        if ts_hits >= max(1, len(non_empty[:10]) // 2) or any(tok in col.lower() for tok in ("time", "timestamp", "date", "recorded_at")):
            if _parse_iso_timestamp(non_empty[0]) is not None:
                inferred_types[col] = "timestamp"
                if detected_timestamp_col is None:
                    detected_timestamp_col = col
                continue
        num_hits = 0
        for v in non_empty:
            try:
                float(v)
                num_hits += 1
            except ValueError:
                pass
        inferred_types[col] = "number" if num_hits == len(non_empty) else "string"

    if detected_timestamp_col is None and columns:
        for col in columns:
            if inferred_types.get(col) == "timestamp":
                detected_timestamp_col = col
                break

    median_dt: Optional[float] = None
    if detected_timestamp_col and len(rows) >= 2:
        dts: List[float] = []
        parsed = [_parse_iso_timestamp(r.get(detected_timestamp_col)) for r in rows[:200]]
        parsed = [p for p in parsed if p is not None]
        for a, b in zip(parsed, parsed[1:]):
            diff = (b - a).total_seconds()
            if diff > 0:
                dts.append(diff)
        if dts:
            median_dt = round(statistics.median(dts), 2)

    suggested_window = 60
    if median_dt is not None:
        if median_dt <= 2.0:
            suggested_window = 60
        elif median_dt <= 15.0:
            suggested_window = 300
        elif median_dt <= 60.0:
            suggested_window = 300
        else:
            suggested_window = max(60, int(round(median_dt)))

    return {
        "filename": filename,
        "columns": columns,
        "inferred_types": inferred_types,
        "detected_timestamp_col": detected_timestamp_col,
        "row_count_sampled": len(rows),
        "median_dt_seconds": median_dt,
        "suggested_window_seconds": suggested_window,
        "sample_rows": rows[:sample_limit],
    }


class DynamicCSVAdapter:
    """Ingests user-mapped arbitrary industrial CSVs into Parquet + Supabase evidence_streams."""

    def __init__(self) -> None:
        self.storage = StorageService()

    def ingest_csv_to_windows(
        self,
        *,
        raw_bytes: bytes,
        filename: str,
        profile: DatasetProfile,
        tenant_id: str,
        asset_id: str,
        timestamp_col: str,
        channel_mappings: List[Dict[str, Any]],
        window_seconds: int = 300,
    ) -> Dict[str, Any]:
        """Vectorized Polars CSV ingestion, window aggregation, ZSTD Parquet export, and DB persistence."""
        try:
            raw_df = pl.read_csv(
                io.BytesIO(raw_bytes),
                infer_schema_length=500,
                ignore_errors=True,
                try_parse_dates=False,
            )
        except Exception as exc:
            raise ValueError(f"Failed to parse CSV: {exc}") from exc

        if raw_df.is_empty() or timestamp_col not in raw_df.columns:
            raise ValueError(f"No valid timestamped rows found using column '{timestamp_col}'.")

        ts_dtype = raw_df.schema[timestamp_col]
        if ts_dtype.is_numeric():
            epoch_expr = pl.col(timestamp_col).cast(pl.Float64, strict=False)
            ts_expr = (
                pl.when(epoch_expr > 1e12)
                .then((epoch_expr * 1000.0).cast(pl.Int64))
                .otherwise((epoch_expr * 1_000_000.0).cast(pl.Int64))
                .cast(pl.Datetime("us", "UTC"))
            )
        else:
            raw_ts = pl.col(timestamp_col).cast(pl.Utf8).str.strip_chars()
            num_ts = raw_ts.cast(pl.Float64, strict=False)
            epoch_from_str = (
                pl.when(num_ts > 1e12)
                .then((num_ts * 1000.0).cast(pl.Int64))
                .otherwise((num_ts * 1_000_000.0).cast(pl.Int64))
                .cast(pl.Datetime("us", "UTC"))
            )
            ts_expr = pl.coalesce(
                [
                    raw_ts.str.to_datetime(time_zone="UTC", strict=False),
                    raw_ts.str.to_datetime("%Y-%m-%d %H:%M:%S%.f", time_zone="UTC", strict=False),
                    raw_ts.str.to_datetime("%Y-%m-%d %H:%M:%S", time_zone="UTC", strict=False),
                    raw_ts.str.to_datetime("%Y/%m/%d %H:%M:%S", time_zone="UTC", strict=False),
                    raw_ts.str.to_datetime("%d-%m-%Y %H:%M:%S", time_zone="UTC", strict=False),
                    raw_ts.str.to_datetime("%m/%d/%Y %H:%M:%S", time_zone="UTC", strict=False),
                    epoch_from_str,
                ]
            )

        mapped_pairs: List[tuple] = []
        seen_ch = set()
        for m in channel_mappings:
            csv_col = m.get("csv_col") or m.get("name")
            ch_name = m.get("channel_name") or m.get("name") or csv_col
            if not csv_col or not ch_name or ch_name in seen_ch:
                continue
            seen_ch.add(ch_name)
            mapped_pairs.append((csv_col, ch_name))

        select_exprs: List[pl.Expr] = [ts_expr.alias("__ts")]
        for csv_col, ch_name in mapped_pairs:
            if csv_col in raw_df.columns:
                select_exprs.append(pl.col(csv_col).cast(pl.Float64, strict=False).alias(ch_name))
            else:
                select_exprs.append(pl.lit(None, dtype=pl.Float64).alias(ch_name))

        df = raw_df.select(select_exprs).filter(pl.col("__ts").is_not_null())
        if df.is_empty():
            raise ValueError(f"No valid timestamped rows found using column '{timestamp_col}'.")

        df = df.with_columns((pl.col("__ts").dt.epoch("us").cast(pl.Float64) / 1_000_000.0).alias("__epoch")).sort("__epoch")
        rows_ingested = df.height
        w_sec = max(10, int(window_seconds))
        base_epoch = float(df["__epoch"][0])
        df = df.with_columns((((pl.col("__epoch") - base_epoch) // w_sec).cast(pl.Int64) + 1).alias("bucket_idx"))

        now_iso = datetime.now(timezone.utc).isoformat()
        file_sha = hashlib.sha256(raw_bytes).hexdigest()

        # Store raw CSV slice as ZSTD Parquet in object storage
        parquet_buf = io.BytesIO()
        df.drop(["__ts", "bucket_idx"]).write_parquet(parquet_buf, compression="zstd")
        parquet_bytes = parquet_buf.getvalue()
        parquet_sha = hashlib.sha256(parquet_bytes).hexdigest()
        storage_path = f"telemetry/{tenant_id}/{asset_id}/{profile.profile_id}_{uuid4().hex[:8]}.parquet"
        self.storage.upload(storage_path, parquet_bytes, mime_type="application/octet-stream")

        mapped_names = [ch_name for _, ch_name in mapped_pairs]
        unit_by_name = {
            (m.get("channel_name") or m.get("name")): (m.get("unit") or "")
            for m in channel_mappings
            if m.get("channel_name") or m.get("name")
        }
        comp_by_name = {
            (m.get("channel_name") or m.get("name")): (str(m.get("component") or "primary_system").strip() or "primary_system")
            for m in channel_mappings
            if m.get("channel_name") or m.get("name")
        }

        agg_exprs: List[pl.Expr] = [
            pl.col("__ts").last().alias("__ev_dt"),
            pl.len().alias("__sample_count"),
        ]
        for ch in mapped_names:
            agg_exprs.extend([
                pl.col(ch).mean().alias(f"{ch}__mean"),
                pl.col(ch).median().alias(f"{ch}__median"),
                pl.col(ch).min().alias(f"{ch}__min"),
                pl.col(ch).max().alias(f"{ch}__max"),
                pl.col(ch).drop_nulls().last().alias(f"{ch}__last"),
            ])

        agg_df = df.group_by("bucket_idx", maintain_order=True).agg(agg_exprs).sort("bucket_idx")

        evidence_rows: List[Dict[str, Any]] = []
        preview_windows: List[Dict[str, Any]] = []
        for row in agg_df.iter_rows(named=True):
            cycle_id = int(row["bucket_idx"])
            ev_dt = row["__ev_dt"]
            sample_count = int(row["__sample_count"])
            comp_groups: Dict[str, Dict[str, Any]] = {}
            summary_means: Dict[str, Any] = {}
            for ch in mapped_names:
                comp_key = comp_by_name.get(ch, "primary_system")
                comp_sensors = comp_groups.setdefault(comp_key, {})
                mean_raw = row.get(f"{ch}__mean")
                if mean_raw is not None:
                    mean_v = round(float(mean_raw), 4)
                    med_raw = row.get(f"{ch}__median")
                    min_raw = row.get(f"{ch}__min")
                    max_raw = row.get(f"{ch}__max")
                    last_raw = row.get(f"{ch}__last")
                    comp_sensors[ch] = {
                        "mean": mean_v,
                        "median": round(float(med_raw if med_raw is not None else mean_raw), 4),
                        "min": round(float(min_raw if min_raw is not None else mean_raw), 4),
                        "max": round(float(max_raw if max_raw is not None else mean_raw), 4),
                        "latest": round(float(last_raw if last_raw is not None else mean_raw), 4),
                        "unit": unit_by_name.get(ch, ""),
                        "status": "VALID",
                    }
                    summary_means[ch] = mean_v
                else:
                    comp_sensors[ch] = {"latest": None, "unit": unit_by_name.get(ch, ""), "status": "FAULT"}
                    summary_means[ch] = None

            canonical = {
                "schema_version": "canonical_observation.v1",
                "profile_id": profile.profile_id,
                "tenant_id": tenant_id,
                "asset": {"asset_id": asset_id, "type": profile.asset_class},
                "operating_context": "LOADED",
                "raw_csv_sha256": file_sha,
                "timestamps": {
                    "event_time": ev_dt.isoformat(),
                    "documented_time": ev_dt.isoformat(),
                    "ingestion_time": now_iso,
                    "available_time": now_iso,
                },
                "measurements": {
                    "components": comp_groups,
                    "cycle_id": cycle_id,
                    "sample_count": sample_count,
                },
            }
            evidence_rows.append({
                "tenant_id": tenant_id,
                "asset_id": asset_id,
                "component_id": "primary_system",
                "evidence_type": "TELEMETRY_CYCLE",
                "cycle_id": cycle_id,
                "raw_file_name": filename,
                "raw_storage_path": storage_path,
                "raw_file_sha256": parquet_sha,
                "event_time": ev_dt.isoformat(),
                "documented_time": ev_dt.isoformat(),
                "ingestion_time": now_iso,
                "available_time": now_iso,
                "quality_flag": "NOMINAL",
                "canonical_data": canonical,
            })
            preview_windows.append({
                "cycle_id": cycle_id,
                "event_time": ev_dt.isoformat(),
                "sample_count": sample_count,
                "channels": summary_means,
            })

        sb = get_supabase_workspace_client()
        persisted_db = False
        if sb.connected:
            sb.ensure_tenant(tenant_id, industry="Custom Industrial Fleet")
            persisted_db = sb.insert_evidence_windows(evidence_rows)

        return {
            "profile_id": profile.profile_id,
            "tenant_id": tenant_id,
            "asset_id": asset_id,
            "filename": filename,
            "raw_csv_sha256": file_sha,
            "parquet_sha256": parquet_sha,
            "storage_path": storage_path,
            "rows_ingested": rows_ingested,
            "windows_created": len(evidence_rows),
            "persisted_to_supabase": persisted_db,
            "windows_preview": preview_windows[:12],
        }
