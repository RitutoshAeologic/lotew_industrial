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
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        parsed_rows: List[Dict[str, Any]] = []
        for idx, raw_row in enumerate(reader):
            ts = _parse_iso_timestamp(raw_row.get(timestamp_col))
            if ts is None:
                continue
            item: Dict[str, Any] = {"__ts": ts, "__epoch": ts.timestamp()}
            for m in channel_mappings:
                csv_col = m.get("csv_col") or m.get("name")
                ch_name = m.get("channel_name") or m.get("name") or csv_col
                if not csv_col or not ch_name:
                    continue
                raw_val = raw_row.get(csv_col)
                try:
                    item[ch_name] = float(raw_val) if raw_val not in (None, "") else None
                except ValueError:
                    item[ch_name] = None
            parsed_rows.append(item)

        if not parsed_rows:
            raise ValueError(f"No valid timestamped rows found using column '{timestamp_col}'.")

        parsed_rows.sort(key=lambda r: r["__epoch"])
        w_sec = max(10, int(window_seconds))
        buckets: Dict[int, List[Dict[str, Any]]] = {}
        base_epoch = parsed_rows[0]["__epoch"]
        for r in parsed_rows:
            bucket_idx = int((r["__epoch"] - base_epoch) // w_sec) + 1
            buckets.setdefault(bucket_idx, []).append(r)

        now_iso = datetime.now(timezone.utc).isoformat()
        file_sha = hashlib.sha256(raw_bytes).hexdigest()

        # Store raw CSV slice as ZSTD Parquet in object storage
        pl_rows = [{k: v for k, v in r.items() if k != "__ts"} for r in parsed_rows]
        parquet_buf = io.BytesIO()
        pl.DataFrame(pl_rows).write_parquet(parquet_buf, compression="zstd")
        parquet_bytes = parquet_buf.getvalue()
        parquet_sha = hashlib.sha256(parquet_bytes).hexdigest()
        storage_path = f"telemetry/{tenant_id}/{asset_id}/{profile.profile_id}_{uuid4().hex[:8]}.parquet"
        self.storage.upload(storage_path, parquet_bytes, mime_type="application/octet-stream")

        mapped_names = [m.get("channel_name") or m.get("name") for m in channel_mappings if m.get("channel_name") or m.get("name")]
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

        evidence_rows: List[Dict[str, Any]] = []
        preview_windows: List[Dict[str, Any]] = []
        for cycle_id, rows in sorted(buckets.items()):
            ev_dt = rows[-1]["__ts"]
            comp_groups: Dict[str, Dict[str, Any]] = {}
            summary_means: Dict[str, Any] = {}
            for ch in mapped_names:
                comp_key = comp_by_name.get(ch, "primary_system")
                comp_sensors = comp_groups.setdefault(comp_key, {})
                vals = [r[ch] for r in rows if r.get(ch) is not None]
                if vals:
                    mean_v = round(sum(vals) / len(vals), 4)
                    comp_sensors[ch] = {
                        "mean": mean_v,
                        "median": round(statistics.median(vals), 4),
                        "min": round(min(vals), 4),
                        "max": round(max(vals), 4),
                        "latest": round(vals[-1], 4),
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
                    "sample_count": len(rows),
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
                "sample_count": len(rows),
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
            "rows_ingested": len(parsed_rows),
            "windows_created": len(evidence_rows),
            "persisted_to_supabase": persisted_db,
            "windows_preview": preview_windows[:12],
        }
