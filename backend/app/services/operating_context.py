"""
Operating Context & Safety Restriction Classifier (Dataset-Agnostic + MetroPT-3).

Classifies air compressor telemetry windows into:
- LOADED   (COMP == 0, motor current active ~5-9 A, outlet pressure building)
- UNLOADED (COMP == 1, compressor idling ~3.5-4.9 A, near-zero TP2)
- OFFLINE  (motor current < 0.5 A)
- SENSOR_GAP (time gap > gap_threshold_seconds, missing/corrupt primary sensors)

Verified UCI MetroPT-3 signal polarities:
- LPS == 1       -> Low Pressure Switch Alert (WAIT safety restriction)
- Oil_level == 0 -> Low Oil Level Alert (WAIT safety restriction; 1 = Normal Oil)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

OperatingContextType = Literal["LOADED", "UNLOADED", "OFFLINE", "SENSOR_GAP", "STEADY_CYCLE"]


class ContextClassificationResult(BaseModel):
    operating_context: OperatingContextType
    is_active_loaded: bool = False
    is_healthy_for_maturation: bool = False
    wait_restrictions: List[str] = Field(default_factory=list)
    missing_or_faulty_channels: List[str] = Field(default_factory=list)
    gap_seconds: Optional[float] = None
    rationale: str = ""


def _extract_value(channel_map: Dict[str, Any], name: str) -> Optional[float]:
    raw = channel_map.get(name)
    if raw is None:
        return None
    if isinstance(raw, dict):
        if raw.get("is_fault") or raw.get("status") == "FAULT":
            return None
        for key in ("value", "median", "mean", "latest"):
            if raw.get(key) is not None:
                try:
                    return float(raw[key])
                except (TypeError, ValueError):
                    return None
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _is_fault(channel_map: Dict[str, Any], name: str) -> bool:
    raw = channel_map.get(name)
    if isinstance(raw, dict):
        return bool(raw.get("is_fault") or raw.get("status") == "FAULT" or raw.get("value") is None)
    return raw is None


def classify_operating_context(
    channel_values: Dict[str, Any],
    profile_id: str = "metropt3_air_compressor",
    previous_event_time: Optional[datetime] = None,
    current_event_time: Optional[datetime] = None,
    gap_seconds: Optional[float] = None,
    gap_threshold_seconds: float = 60.0,
) -> ContextClassificationResult:
    """
    Deterministically classifies operating context from canonical channel readings.
    Prevents UNLOADED/OFFLINE low TP2 readings from triggering false air-leak alerts.
    """
    if profile_id == "uci_hydraulic_test_bench":
        ps1_fault = _is_fault(channel_values, "PS1")
        if ps1_fault:
            return ContextClassificationResult(
                operating_context="SENSOR_GAP",
                missing_or_faulty_channels=["PS1"],
                rationale="Mandatory PS1 channel missing or faulted.",
            )
        return ContextClassificationResult(
            operating_context="STEADY_CYCLE",
            is_active_loaded=True,
            is_healthy_for_maturation=True,
            rationale="UCI Hydraulic 60s cycle.",
        )

    computed_gap = gap_seconds
    if computed_gap is None and previous_event_time and current_event_time:
        computed_gap = max(0.0, (current_event_time - previous_event_time).total_seconds())

    faulty: List[str] = []
    for req in ("TP2", "TP3", "Oil_temperature", "Motor_current", "COMP"):
        if _is_fault(channel_values, req) or _extract_value(channel_values, req) is None:
            faulty.append(req)

    # Check safety WAIT switches even before mode split
    wait_flags: List[str] = []
    lps_val = _extract_value(channel_values, "LPS")
    oil_lvl = _extract_value(channel_values, "Oil_level")
    if lps_val is not None and lps_val >= 0.5:
        wait_flags.append("LPS=1 (Low Pressure Switch alert active)")
    if oil_lvl is not None and oil_lvl < 0.5:
        wait_flags.append("Oil_level=0 (Low oil level alert active)")

    if (computed_gap is not None and computed_gap > gap_threshold_seconds) or faulty:
        reasons = []
        if computed_gap is not None and computed_gap > gap_threshold_seconds:
            reasons.append(f"telemetry gap {computed_gap:.0f}s > {gap_threshold_seconds:.0f}s")
        if faulty:
            reasons.append(f"missing/faulted channels: {', '.join(faulty)}")
        return ContextClassificationResult(
            operating_context="SENSOR_GAP",
            is_active_loaded=False,
            is_healthy_for_maturation=False,
            wait_restrictions=wait_flags,
            missing_or_faulty_channels=faulty,
            gap_seconds=computed_gap,
            rationale=f"SENSOR_GAP ({'; '.join(reasons)}).",
        )

    motor_current = _extract_value(channel_values, "Motor_current") or 0.0
    comp_valve = _extract_value(channel_values, "COMP")
    tp2 = _extract_value(channel_values, "TP2") or 0.0
    oil_temp = _extract_value(channel_values, "Oil_temperature") or 0.0
    dv_pressure = _extract_value(channel_values, "DV_pressure") or 0.0

    # OFFLINE when compressor motor is off
    if motor_current < 0.5:
        return ContextClassificationResult(
            operating_context="OFFLINE",
            is_active_loaded=False,
            is_healthy_for_maturation=False,
            wait_restrictions=wait_flags,
            gap_seconds=computed_gap,
            rationale=f"OFFLINE (Motor_current={motor_current:.2f} A < 0.5 A).",
        )

    # UNLOADED when intake valve COMP == 1 (approx 3.5-4.9A idling, TP2 ~ 0 bar)
    if comp_valve is not None and comp_valve >= 0.5:
        return ContextClassificationResult(
            operating_context="UNLOADED",
            is_active_loaded=False,
            is_healthy_for_maturation=False,
            wait_restrictions=wait_flags,
            gap_seconds=computed_gap,
            rationale=(
                f"UNLOADED idling (COMP=1, TP2={tp2:.2f} bar, Motor_current={motor_current:.2f} A). "
                "Near-zero TP2 is expected while unloaded and does NOT indicate an air leak."
            ),
        )

    # LOADED when COMP == 0 and compressor motor is actively compressing air
    in_healthy_loaded = (
        len(wait_flags) == 0
        and tp2 >= 7.5
        and oil_temp <= 75.0
        and dv_pressure <= 1.0
        and motor_current <= 9.0
    )
    return ContextClassificationResult(
        operating_context="LOADED",
        is_active_loaded=True,
        is_healthy_for_maturation=in_healthy_loaded,
        wait_restrictions=wait_flags,
        gap_seconds=computed_gap,
        rationale=(
            f"LOADED compression (COMP=0, TP2={tp2:.2f} bar, Oil_temp={oil_temp:.1f} degC, "
            f"Motor_current={motor_current:.2f} A)."
        ),
    )
