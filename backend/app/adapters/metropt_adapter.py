"""
UCI MetroPT-3 Air Production Unit (APU) Multi-Sensor Telemetry Adapter.

Hybrid Windowing Architecture (per UCI #791 actual ~10s sampling cadence):
- Authoritative Evaluation Windows: 5-minute windows (~30 raw rows/window)
- High-Resolution Replay Stream: native ~10s raw row timestamps inside each episode
- Preserves raw UCI column spelling (`DV_eletric` without 'c')
- Verifies real polarities (`Oil_level == 1` OK, `0` Low Oil Alert; `LPS == 1` Low Pressure Switch Fault; `COMP == 0` LOADED, `COMP == 1` UNLOADED)
- Compresses raw window slices to ZSTD Apache Parquet + SHA-256 + CanonicalObservation v1
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import polars as pl

from ..models.canonical import CanonicalObservation, TimestampsBlock
from ..services.operating_context import classify_operating_context
from .base import BaseIndustryAdapter

logger = logging.getLogger("lotew.industrial.adapters.metropt")

# Exact UCI MetroPT-3 15 sensor columns (preserving raw `DV_eletric` spelling)
METROPT_SENSOR_SPECS: Dict[str, Dict[str, Any]] = {
    "TP2": {"component": "compressor", "unit": "bar", "name": "Compressor Outlet Pressure"},
    "TP3": {"component": "pneumatic_panel", "unit": "bar", "name": "Pneumatic Panel Pressure"},
    "H1": {"component": "separator", "unit": "bar", "name": "Cyclone Separator Discharge Pressure"},
    "DV_pressure": {"component": "dryer", "unit": "bar", "name": "Dryer Valve Pressure Drop"},
    "Reservoirs": {"component": "reservoir", "unit": "bar", "name": "Air Tank Outlet Pressure"},
    "Oil_temperature": {"component": "oil_circuit", "unit": "degC", "name": "Compressor Oil Temperature"},
    "Motor_current": {"component": "motor", "unit": "A", "name": "3-Phase Motor Current"},
    "COMP": {"component": "intake", "unit": "bool", "name": "Intake Valve (0=LOADED, 1=UNLOADED)"},
    "DV_eletric": {"component": "dryer", "unit": "bool", "name": "Dryer Valve Solenoid (raw DV_eletric)"},
    "Towers": {"component": "dryer", "unit": "bool", "name": "Dryer Tower Toggle"},
    "MPG": {"component": "intake", "unit": "bool", "name": "Air Intake Start Flag"},
    "LPS": {"component": "compressor", "unit": "bool", "name": "Low Pressure Switch Alert (1=FAULT)"},
    "Pressure_switch": {"component": "dryer", "unit": "bool", "name": "Dryer Discharge Switch"},
    "Oil_level": {"component": "oil_circuit", "unit": "bool", "name": "Low Oil Level Indicator (0=LOW_OIL_ALERT, 1=OK)"},
    "Caudal_impulses": {"component": "compressor", "unit": "pulses", "name": "Air Flow Pulse Count"},
}

METROPT_PLAUSIBILITY_LIMITS: Dict[str, Tuple[float, float]] = {
    "TP2": (-1.0, 15.0),
    "TP3": (-1.0, 15.0),
    "H1": (-1.0, 15.0),
    "DV_pressure": (-1.0, 12.0),
    "Reservoirs": (-1.0, 15.0),
    "Oil_temperature": (-10.0, 130.0),
    "Motor_current": (-0.5, 20.0),
    "COMP": (0.0, 1.0),
    "DV_eletric": (0.0, 1.0),
    "Towers": (0.0, 1.0),
    "MPG": (0.0, 1.0),
    "LPS": (0.0, 1.0),
    "Pressure_switch": (0.0, 1.0),
    "Oil_level": (0.0, 1.0),
    "Caudal_impulses": (0.0, 5.0),
}

# Client-Confirmed MetroPT-3 Episodes (Feb - Jul 2020) documented in UCI MetroPT-3 literature
METROPT_EPISODES: Dict[str, Dict[str, Any]] = {
    "FEB_HEALTHY": {
        "episode_id": "FEB_HEALTHY",
        "title": "Normal Operating Period (Feb 1, 2020)",
        "start_utc": "2020-02-01T00:00:00+00:00",
        "end_utc": "2020-02-01T23:59:59+00:00",
        "baseline_id": "BL-APU01-v1",
        "provisional_status": "CONFIRMED_DATASET_PERIOD",
    },
    "APR_18": {
        "episode_id": "APR_18",
        "title": "Episode 1: Air Leak (Apr 18, 2020, 00:00–23:59)",
        "start_utc": "2020-04-18T00:00:00+00:00",
        "end_utc": "2020-04-18T23:59:59+00:00",
        "baseline_id": "BL-APU01-v1",
        "provisional_status": "CLIENT_CONFIRMED",
    },
    "JUN_05_08": {
        "episode_id": "JUN_05_08",
        "title": "Episode 2: Air Leak & Maintenance (Jun 5 10:00 – Jun 7 14:30; Maint. Jun 8 16:00)",
        "start_utc": "2020-06-05T10:00:00+00:00",
        "end_utc": "2020-06-08T23:59:59+00:00",
        "baseline_id": "BL-APU01-v2",
        "provisional_status": "CLIENT_CONFIRMED",
    },
    "JUL_15_16": {
        "episode_id": "JUL_15_16",
        "title": "Episode 3: Air Leak & Maintenance (Jul 15 14:30–19:00; Maint. Jul 16 00:00)",
        "start_utc": "2020-07-15T12:00:00+00:00",
        "end_utc": "2020-07-16T04:00:00+00:00",
        "baseline_id": "BL-APU01-v2",
        "provisional_status": "CLIENT_CONFIRMED",
    },
}


def _parse_ts(val: str) -> datetime:
    cleaned = str(val).strip().replace(" ", "T")
    if not cleaned.endswith("Z") and "+" not in cleaned:
        cleaned += "+00:00"
    return datetime.fromisoformat(cleaned.replace("Z", "+00:00"))


class MetroPTAdapter(BaseIndustryAdapter):
    """
    Processes authentic UCI MetroPT-3 Air Production Unit (APU) telemetry into
    5-minute authoritative CanonicalObservation v1 windows + ZSTD Parquet archives.
    """

    def __init__(self, data_dir: Path, anchor_epoch: str = "2020-02-01T00:00:00+00:00"):
        self.data_dir = Path(data_dir)
        self.anchor_epoch = anchor_epoch
        self.anchor_dt = datetime.fromisoformat(anchor_epoch.replace("Z", "+00:00"))

    def resolve_csv_path(self, episode_id: Optional[str] = None) -> Optional[Path]:
        """Finds episode slice CSV first for speed, otherwise full MetroPT3 CSV."""
        resolved_ep = "JUL_15_16" if episode_id == "MAY_29" else episode_id
        if resolved_ep:
            slice_path = self.data_dir / "episodes" / f"{resolved_ep.lower()}.csv"
            if slice_path.exists():
                return slice_path
        for candidate_name in (
            "MetroPT3(AirCompressor).csv",
            "MetroPT3.csv",
            "metropt3.csv",
        ):
            p = self.data_dir / candidate_name
            if p.exists():
                return p
        return None

    def load_episode_dataframe(
        self,
        episode_id: str = "FEB_HEALTHY",
        limit_rows: Optional[int] = None,
    ) -> pl.DataFrame:
        """
        Loads real rows from MetroPT-3 CSV for the requested episode window.
        Raises FileNotFoundError with actionable download guidance if raw data is missing.
        """
        resolved_ep = "JUL_15_16" if episode_id == "MAY_29" else episode_id
        ep = METROPT_EPISODES.get(resolved_ep, METROPT_EPISODES["FEB_HEALTHY"])
        csv_path = self.resolve_csv_path(episode_id=resolved_ep)
        if csv_path is None:
            raise FileNotFoundError(
                f"MetroPT-3 raw CSV not found in '{self.data_dir}'. "
                "Download UCI #791 dataset into backend/data/metropt/."
            )

        lf = pl.scan_csv(csv_path, try_parse_dates=True)
        # Drop leading unnamed index column if present
        cols = lf.collect_schema().names()
        if cols and (cols[0] == "" or cols[0].startswith("column_")):
            lf = lf.drop(cols[0])

        # Only filter timestamp range when reading the full 1.5M-row master CSV
        if "episodes" not in str(csv_path.parent):
            start_dt = _parse_ts(ep["start_utc"]).replace(tzinfo=None)
            end_dt = _parse_ts(ep["end_utc"]).replace(tzinfo=None)
            lf = lf.with_columns(
                pl.col("timestamp").cast(pl.Datetime, strict=False)
            ).filter(
                (pl.col("timestamp") >= start_dt) & (pl.col("timestamp") <= end_dt)
            )
        if limit_rows:
            lf = lf.limit(limit_rows)
        return lf.collect()

    def build_window_slices(
        self,
        df: pl.DataFrame,
        window_seconds: int = 300,
    ) -> List[Tuple[int, datetime, pl.DataFrame]]:
        """Groups raw ~10s telemetry rows into deterministic 5-minute evaluation windows."""
        if df.height == 0:
            return []
        df_sorted = df.with_columns(
            pl.col("timestamp").cast(pl.Datetime, strict=False)
        ).sort("timestamp")

        base_ts = df_sorted["timestamp"][0]
        if base_ts is None:
            return []

        df_bucketed = df_sorted.with_columns(
            ((pl.col("timestamp") - base_ts).dt.total_seconds() // window_seconds)
            .cast(pl.Int64)
            .alias("_window_idx")
        )
        windows: List[Tuple[int, datetime, pl.DataFrame]] = []
        for idx, sub in df_bucketed.group_by("_window_idx", maintain_order=True):
            w_idx = int(idx[0] if isinstance(idx, tuple) else idx) + 1
            last_ts = sub["timestamp"][-1]
            if isinstance(last_ts, str):
                ev_dt = _parse_ts(last_ts)
            else:
                ev_dt = last_ts.replace(tzinfo=timezone.utc) if last_ts.tzinfo is None else last_ts
            windows.append((w_idx, ev_dt, sub.drop("_window_idx")))
        return windows

    def extract_canonical(
        self,
        cycle_id: int = 1,
        tenant_id: str = "metro_porto",
        asset_id: str = "APU-TRN-01",
        episode_id: Optional[str] = None,
        window_df: Optional[pl.DataFrame] = None,
        simulate_packet_loss_pct: float = 0.0,
        simulate_distortion: Optional[str] = None,
        previous_event_time: Optional[datetime] = None,
        **kwargs,
    ) -> Tuple[CanonicalObservation, bytes, str, Dict[str, Any]]:
        """
        Extracts a CanonicalObservation v1 + ZSTD Parquet archive for a single
        5-minute MetroPT-3 evaluation window (`cycle_id` = 1-based window index).
        """
        t_ingest = datetime.now(timezone.utc)
        t0 = time.perf_counter()

        ep_key = episode_id or "FEB_HEALTHY"
        if window_df is None:
            df = self.load_episode_dataframe(episode_id=ep_key)
            windows = self.build_window_slices(df, window_seconds=300)
            if not windows:
                raise ValueError(f"No rows available for MetroPT-3 episode '{ep_key}'")
            target_idx = min(max(1, cycle_id), len(windows)) - 1
            resolved_cycle, event_dt, w_df = windows[target_idx]
        else:
            resolved_cycle = cycle_id
            w_df = window_df
            last_raw = w_df["timestamp"][-1]
            event_dt = (
                _parse_ts(last_raw)
                if isinstance(last_raw, str)
                else (last_raw.replace(tzinfo=timezone.utc) if last_raw.tzinfo is None else last_raw)
            )

        measurements_by_component: Dict[str, Dict[str, Any]] = {}
        channel_summary_map: Dict[str, Any] = {}
        anomalies_detected: List[str] = []
        raw_df_dict: Dict[str, Any] = {"timestamp": [str(x) for x in w_df["timestamp"].to_list()]}

        for sensor_id, spec in METROPT_SENSOR_SPECS.items():
            comp = spec["component"]
            if comp not in measurements_by_component:
                measurements_by_component[comp] = {}

            if sensor_id not in w_df.columns:
                anomalies_detected.append(f"Missing column {sensor_id}")
                measurements_by_component[comp][sensor_id] = {
                    "status": "FAULT",
                    "fault_code": "MISSING_COLUMN",
                    "value": None,
                    "unit": spec["unit"],
                }
                channel_summary_map[sensor_id] = {"is_fault": True, "value": None, "unit": spec["unit"]}
                continue

            arr = w_df[sensor_id].cast(pl.Float64, strict=False).to_numpy()
            if simulate_packet_loss_pct > 0.0:
                rng = np.random.default_rng(seed=resolved_cycle + abs(hash(sensor_id)) % 997)
                mask = rng.random(len(arr)) < (simulate_packet_loss_pct / 100.0)
                arr = np.where(mask, np.nan, arr)

            if simulate_distortion == "FLATLINE" and sensor_id == "TP2":
                arr = np.zeros_like(arr)
                anomalies_detected.append("Simulated flatline on TP2 (0.0 bar constant)")
            elif simulate_distortion == "SPIKE" and sensor_id == "TP2":
                arr = np.where(np.arange(len(arr)) == len(arr) // 2, 99.0, arr)
                anomalies_detected.append("Simulated physical plausibility spike on TP2 (99.0 bar)")

            raw_df_dict[sensor_id] = arr.tolist()
            valid = arr[~np.isnan(arr)]
            if len(valid) == 0:
                anomalies_detected.append(f"100% packet loss on {sensor_id}")
                measurements_by_component[comp][sensor_id] = {
                    "status": "FAULT",
                    "fault_code": "SENSOR_TIMEOUT",
                    "value": None,
                    "unit": spec["unit"],
                }
                channel_summary_map[sensor_id] = {"is_fault": True, "value": None, "unit": spec["unit"]}
                continue

            p_min, p_max = METROPT_PLAUSIBILITY_LIMITS[sensor_id]
            clean = valid[(valid >= p_min) & (valid <= p_max)]
            if len(clean) == 0:
                anomalies_detected.append(f"Plausibility envelope violation on {sensor_id}")
                measurements_by_component[comp][sensor_id] = {
                    "status": "FAULT",
                    "fault_code": "PLAUSIBILITY_VIOLATION",
                    "value": None,
                    "unit": spec["unit"],
                }
                channel_summary_map[sensor_id] = {"is_fault": True, "value": None, "unit": spec["unit"]}
                continue

            median_v = float(np.median(clean))
            mad_v = float(np.median(np.abs(clean - median_v)))
            latest_v = float(clean[-1])
            stats = {
                "latest": round(latest_v, 4),
                "median": round(median_v, 4),
                "mad": round(mad_v, 4),
                "min": round(float(np.min(clean)), 4),
                "max": round(float(np.max(clean)), 4),
                "samples_count": int(len(clean)),
                "unit": spec["unit"],
                "rate_hz": 0.1,
            }
            measurements_by_component[comp][sensor_id] = stats
            channel_summary_map[sensor_id] = {
                "value": stats["latest"],
                "median": stats["median"],
                "unit": spec["unit"],
                "is_fault": False,
            }

        # Check timestamps gap within window vs prior window
        raw_ts = w_df["timestamp"].to_list()
        max_intra_gap = 0.0
        for i in range(1, len(raw_ts)):
            dt_prev = _parse_ts(raw_ts[i - 1]) if isinstance(raw_ts[i - 1], str) else raw_ts[i - 1]
            dt_curr = _parse_ts(raw_ts[i]) if isinstance(raw_ts[i], str) else raw_ts[i]
            max_intra_gap = max(max_intra_gap, abs((dt_curr - dt_prev).total_seconds()))

        inter_gap = (
            abs((event_dt - previous_event_time).total_seconds()) - 300.0
            if previous_event_time
            else None
        )
        effective_gap = max(max_intra_gap, inter_gap) if inter_gap is not None else max_intra_gap

        ctx = classify_operating_context(
            channel_values=channel_summary_map,
            profile_id="metropt3_air_compressor",
            gap_seconds=effective_gap if effective_gap > 60.0 else None,
            gap_threshold_seconds=60.0,
        )

        # Compress raw window rows into ZSTD Apache Parquet
        parquet_buf = io.BytesIO()
        pl.DataFrame(raw_df_dict).write_parquet(parquet_buf, compression="zstd")
        parquet_bytes = parquet_buf.getvalue()
        file_sha = self.calculate_sha256(parquet_bytes)

        # 10s-resolution replay preview points mapped from authentic raw rows
        step = max(1, len(w_df) // 30)
        preview_points = []
        for idx_r in range(0, len(w_df), step):
            row = w_df.row(idx_r, named=True)
            preview_points.append({
                "timestamp": str(row.get("timestamp", "")),
                "TP2": round(float(row["TP2"]), 3) if row.get("TP2") is not None else None,
                "TP3": round(float(row["TP3"]), 3) if row.get("TP3") is not None else None,
                "Oil_temperature": round(float(row["Oil_temperature"]), 2) if row.get("Oil_temperature") is not None else None,
                "Motor_current": round(float(row["Motor_current"]), 3) if row.get("Motor_current") is not None else None,
                "COMP": float(row["COMP"]) if row.get("COMP") is not None else None,
                "LPS": float(row["LPS"]) if row.get("LPS") is not None else None,
                "Oil_level": float(row["Oil_level"]) if row.get("Oil_level") is not None else None,
            })

        t_avail = datetime.now(timezone.utc)
        proc_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        ingest_ms = max(1.0, round((t_avail - t_ingest).total_seconds() * 1000.0, 2))
        causal_replay_dt = event_dt + timedelta(seconds=5)
        avail_basis = "DECLARED_HISTORICAL_ASSUMPTION_5S"

        quality_flag = "NOMINAL"
        if ctx.operating_context == "SENSOR_GAP" or anomalies_detected:
            quality_flag = "DEGRADED"
        elif ctx.wait_restrictions:
            quality_flag = "WAIT_RESTRICTION"

        canonical = CanonicalObservation(
            tenant_id=tenant_id,
            profile_id="metropt3_air_compressor",
            operating_context=ctx.operating_context,
            source={
                "adapter": "MetroPTAdapter",
                "dataset": "UCI_MetroPT3_791",
                "episode_id": ep_key,
                "window_index": resolved_cycle,
                "window_seconds": 300,
                "rows_in_window": w_df.height,
            },
            asset={
                "asset_id": asset_id,
                "asset_type": "Rotary Screw Air Compressor (APU)",
                "profile_id": "metropt3_air_compressor",
            },
            timestamps=TimestampsBlock(
                event_time=event_dt,
                ingestion_time=t_ingest,
                available_time=t_avail,
                causal_replay_time=causal_replay_dt,
                availability_basis=avail_basis,
                ingestion_latency_ms=ingest_ms,
                processing_latency_ms=proc_ms,
            ),
            measurements={
                "components": measurements_by_component,
                "operating_context": ctx.model_dump(mode="json"),
                "replay_points_10s": preview_points,
                "anomalies": anomalies_detected,
            },
            metadata={
                "operating_context": ctx.operating_context,
                "wait_restrictions": ctx.wait_restrictions,
                "episode_id": ep_key,
                "causal_replay_time": causal_replay_dt.isoformat(),
                "availability_basis": avail_basis,
            },
        )

        meta = {
            "quality_flag": quality_flag,
            "operating_context": ctx.operating_context,
            "wait_restrictions": ctx.wait_restrictions,
            "raw_file_name": f"metropt3_{ep_key.lower()}_w{resolved_cycle}.parquet",
            "anomalies": anomalies_detected,
            "causal_replay_time": causal_replay_dt,
            "availability_basis": avail_basis,
        }
        return canonical, parquet_bytes, file_sha, meta
