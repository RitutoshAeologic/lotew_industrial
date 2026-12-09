"""
Plug-and-Play Dataset Profile Registry & Configuration Service.

Allows the same Lotew engine and UI to switch cleanly across industrial datasets
(starting with MetroPT-3 Air Production Unit as active, while preserving
UCI Hydraulic as DEFERRED for backwards test & FK compatibility).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field

from ..core.config import get_settings

logger = logging.getLogger("lotew.industrial.profiles")


class ChannelSpec(BaseModel):
    channel: str
    label: str
    unit: str
    component: str = "compressor"
    role: str = "primary"  # primary | secondary | state | wait_flag
    safe_loaded: Optional[Tuple[float, float]] = None
    safe_unloaded: Optional[Tuple[float, float]] = None
    safe_min: Optional[float] = None
    safe_max: Optional[float] = None
    fault_value: Optional[float] = None
    plausibility_min: float = -100.0
    plausibility_max: float = 5000.0


class WindowConfig(BaseModel):
    sampling_interval_seconds: int = 10
    window_duration_seconds: int = 300
    replay_point_resolution_seconds: int = 10
    gap_threshold_seconds: int = 60
    stale_ttl_seconds: int = 900


class DatasetProfile(BaseModel):
    profile_id: str
    display_name: str
    asset_class: str
    adapter_key: str
    schema_version: str = "canonical_observation.v1"
    is_active: bool = False
    status: str = "ACTIVE"  # ACTIVE | DEFERRED
    provisional_status: str = "PROVISIONAL_ILLUSTRATIVE"
    provisional_notes: Optional[str] = None
    channels: List[ChannelSpec] = Field(default_factory=list)
    operating_modes: List[str] = Field(default_factory=list)
    chart_primary_channels: List[str] = Field(default_factory=list)
    default_thresholds: Dict[str, Any] = Field(default_factory=dict)
    window_config: WindowConfig = Field(default_factory=WindowConfig)
    action_standard_ids: List[str] = Field(default_factory=list)


def build_default_profiles() -> Dict[str, DatasetProfile]:
    """Constructs the authoritative built-in profile definitions."""
    metro = DatasetProfile(
        profile_id="metropt3_air_compressor",
        display_name="MetroPT-3 Air Production Unit (APU)",
        asset_class="AIR_COMPRESSOR",
        adapter_key="metropt3",
        is_active=True,
        status="ACTIVE",
        provisional_status="PROVISIONAL_ILLUSTRATIVE",
        provisional_notes=(
            "PROVISIONAL_ILLUSTRATIVE: Selected episodes (Apr 18, May 29, Jun 5-8 2020), "
            "900s (15 min) TTL expiry, STD-COMP-* rules, LPS/Oil_level WAIT flags, and "
            "6-window Stage-1 + sign-off Stage-2 BL-v2 maturation await final client confirmation."
        ),
        operating_modes=["LOADED", "UNLOADED", "OFFLINE", "SENSOR_GAP"],
        chart_primary_channels=["TP2", "TP3", "Oil_temperature", "Motor_current"],
        window_config=WindowConfig(
            sampling_interval_seconds=10,
            window_duration_seconds=300,
            replay_point_resolution_seconds=10,
            gap_threshold_seconds=60,
            stale_ttl_seconds=900,
        ),
        default_thresholds={
            "tp2_loaded_min_bar": 7.5,
            "tp2_loaded_max_bar": 9.8,
            "tp3_loaded_min_bar": 7.5,
            "oil_temp_max_c": 75.0,
            "motor_current_loaded_min_a": 5.0,
            "motor_current_loaded_max_a": 9.0,
            "dv_pressure_loaded_leak_max_bar": 1.0,
            "default_ttl_seconds": 900,
            "baseline_v2_required_clean_windows": 6,
            "provisional_status": "PROVISIONAL_ILLUSTRATIVE",
        },
        action_standard_ids=[
            "STD-COMP-INSP-v1",
            "STD-COMP-CONT-v1",
            "STD-COMP-RESTART-v1",
            "STD-COMP-REPAIR-v1",
        ],
        channels=[
            ChannelSpec(
                channel="TP2", label="Compressor Outlet Pressure", unit="bar",
                component="compressor", role="primary", safe_loaded=(7.5, 9.5),
                safe_unloaded=(-0.1, 1.5), safe_min=7.5, safe_max=9.8,
                plausibility_min=-1.0, plausibility_max=15.0,
            ),
            ChannelSpec(
                channel="TP3", label="Pneumatic Panel Pressure", unit="bar",
                component="pneumatic_panel", role="primary", safe_loaded=(7.5, 10.5),
                safe_min=7.5, safe_max=11.0, plausibility_min=-1.0, plausibility_max=15.0,
            ),
            ChannelSpec(
                channel="H1", label="Cyclone Separator Discharge Pressure", unit="bar",
                component="separator", role="secondary", safe_min=-0.2, safe_max=12.0,
                plausibility_min=-1.0, plausibility_max=15.0,
            ),
            ChannelSpec(
                channel="DV_pressure", label="Dryer Valve Pressure Drop", unit="bar",
                component="dryer", role="primary", safe_loaded=(-0.05, 1.0),
                safe_min=-0.2, safe_max=1.0, plausibility_min=-1.0, plausibility_max=12.0,
            ),
            ChannelSpec(
                channel="Reservoirs", label="Air Tank Outlet Pressure", unit="bar",
                component="reservoir", role="primary", safe_loaded=(7.5, 10.5),
                safe_min=7.5, safe_max=11.0, plausibility_min=-1.0, plausibility_max=15.0,
            ),
            ChannelSpec(
                channel="Oil_temperature", label="Compressor Oil Temperature", unit="degC",
                component="oil_circuit", role="primary", safe_min=15.0, safe_max=75.0,
                plausibility_min=-10.0, plausibility_max=130.0,
            ),
            ChannelSpec(
                channel="Motor_current", label="3-Phase Motor Current", unit="A",
                component="motor", role="primary", safe_loaded=(5.0, 8.8),
                safe_unloaded=(3.5, 4.9), safe_min=0.0, safe_max=9.0,
                plausibility_min=-0.5, plausibility_max=20.0,
            ),
            ChannelSpec(
                channel="COMP", label="Intake Valve (0=LOADED, 1=UNLOADED)", unit="bool",
                component="intake", role="state", safe_min=0.0, safe_max=1.0,
                plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="DV_eletric", label="Dryer Valve Solenoid Signal (raw DV_eletric)", unit="bool",
                component="dryer", role="state", safe_min=0.0, safe_max=1.0,
                plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="Towers", label="Dryer Tower Toggle", unit="bool",
                component="dryer", role="state", safe_min=0.0, safe_max=1.0,
                plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="MPG", label="Air Intake Start Flag", unit="bool",
                component="intake", role="state", safe_min=0.0, safe_max=1.0,
                plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="LPS", label="Low Pressure Switch Alert (1=FAULT)", unit="bool",
                component="compressor", role="wait_flag", fault_value=1.0,
                safe_min=0.0, safe_max=0.0, plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="Pressure_switch", label="Dryer Discharge Switch", unit="bool",
                component="dryer", role="state", safe_min=0.0, safe_max=1.0,
                plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="Oil_level", label="Low Oil Level Indicator (0=LOW_OIL_ALERT, 1=OK)", unit="bool",
                component="oil_circuit", role="wait_flag", fault_value=0.0,
                safe_min=1.0, safe_max=1.0, plausibility_min=0.0, plausibility_max=1.0,
            ),
            ChannelSpec(
                channel="Caudal_impulses", label="Air Flow Pulse Count", unit="pulses",
                component="compressor", role="secondary", safe_min=0.0, safe_max=1.0,
                plausibility_min=0.0, plausibility_max=5.0,
            ),
        ],
    )

    hydraulic = DatasetProfile(
        profile_id="uci_hydraulic_test_bench",
        display_name="UCI Hydraulic Test Bench (Deferred)",
        asset_class="HYDRAULIC_RIG",
        adapter_key="hydraulic",
        is_active=False,
        status="DEFERRED",
        provisional_status="CONFIRMED",
        provisional_notes="Deferred legacy dataset preserved for schema & test compatibility.",
        operating_modes=["STEADY_CYCLE"],
        chart_primary_channels=["PS1", "FS1", "TS1", "VS1"],
        window_config=WindowConfig(
            sampling_interval_seconds=1,
            window_duration_seconds=60,
            replay_point_resolution_seconds=60,
            gap_threshold_seconds=10,
            stale_ttl_seconds=600,
        ),
        default_thresholds={"ps1_min_bar": 146.0, "fs1_min_lmin": 18.0, "default_ttl_seconds": 600},
        action_standard_ids=["STD-INSP-v1", "STD-REPL-v1", "STD-CONT-v1"],
        channels=[
            ChannelSpec(channel="PS1", label="Primary Pump Pressure", unit="bar", component="pump", role="primary", safe_min=146.0, safe_max=200.0, plausibility_min=-2.0, plausibility_max=280.0),
            ChannelSpec(channel="FS1", label="Main Circuit Flow Rate", unit="L/min", component="pump", role="primary", safe_min=18.0, safe_max=22.0, plausibility_min=0.0, plausibility_max=25.0),
            ChannelSpec(channel="TS1", label="Oil Temperature upstream Cooler", unit="degC", component="cooler", role="secondary", safe_min=20.0, safe_max=60.0, plausibility_min=-20.0, plausibility_max=100.0),
            ChannelSpec(channel="VS1", label="Pump Vibration Level", unit="mm/s", component="vibration", role="secondary", safe_min=0.0, safe_max=2.0, plausibility_min=0.0, plausibility_max=20.0),
        ],
    )

    scania = DatasetProfile(
        profile_id="scania_fleet",
        display_name="SCANIA Component X Fleet (Deferred)",
        asset_class="COMMERCIAL_TRUCK",
        adapter_key="csv",
        is_active=False,
        status="DEFERRED",
        provisional_status="DEFERRED",
        provisional_notes="Deferred heavy truck fleet profile registered for plug-and-play dataset switching.",
        operating_modes=["HIGHWAY_CRUISE", "IDLE", "WORKSHOP_HOLD"],
        chart_primary_channels=["Spec_Air_Pressure", "Engine_Temp_Hist"],
        window_config=WindowConfig(
            sampling_interval_seconds=60,
            window_duration_seconds=3600,
            replay_point_resolution_seconds=60,
            gap_threshold_seconds=300,
            stale_ttl_seconds=3600,
        ),
        default_thresholds={"default_ttl_seconds": 3600},
        action_standard_ids=[],
        channels=[
            ChannelSpec(channel="Spec_Air_Pressure", label="Air System Supply Histogram", unit="bar", component="component_x", role="primary"),
            ChannelSpec(channel="Engine_Temp_Hist", label="Engine Thermal Histogram", unit="degC", component="engine", role="secondary"),
        ],
    )

    petrobras = DatasetProfile(
        profile_id="petrobras_3w",
        display_name="Petrobras 3W Offshore Wells (Deferred)",
        asset_class="OFFSHORE_WELL",
        adapter_key="csv",
        is_active=False,
        status="DEFERRED",
        provisional_status="DEFERRED",
        provisional_notes="Deferred offshore well transient profile registered for plug-and-play dataset switching.",
        operating_modes=["STEADY_FLOW", "SHUT_IN", "TRANSIENT_EVENT"],
        chart_primary_channels=["P_PDG", "P_TPT", "T_TPT"],
        window_config=WindowConfig(
            sampling_interval_seconds=1,
            window_duration_seconds=300,
            replay_point_resolution_seconds=10,
            gap_threshold_seconds=60,
            stale_ttl_seconds=900,
        ),
        default_thresholds={"default_ttl_seconds": 900},
        action_standard_ids=[],
        channels=[
            ChannelSpec(channel="P_PDG", label="Downhole Gauge Pressure", unit="bar", component="wellhead", role="primary"),
            ChannelSpec(channel="P_TPT", label="Temperature/Pressure Transducer", unit="bar", component="choke", role="primary"),
            ChannelSpec(channel="T_TPT", label="Subsea Wellhead Temperature", unit="degC", component="wellhead", role="secondary"),
        ],
    )

    return {
        metro.profile_id: metro,
        hydraulic.profile_id: hydraulic,
        scania.profile_id: scania,
        petrobras.profile_id: petrobras,
    }


class DatasetProfileService:
    """In-memory + Supabase-synced Dataset Profile Registry."""

    def __init__(self):
        self._profiles: Dict[str, DatasetProfile] = build_default_profiles()
        self._supabase = None
        settings = get_settings()
        if settings.clean_supabase_url and settings.active_supabase_key:
            try:
                from supabase import create_client
                self._supabase = create_client(settings.clean_supabase_url, settings.active_supabase_key)
            except Exception as exc:
                logger.debug("Supabase client unavailable in DatasetProfileService: %s", exc)

    def _sync_from_supabase(self) -> None:
        if not self._supabase:
            return
        try:
            res = self._supabase.schema("platform").table("dataset_profiles").select("*").execute()
            for row in res.data or []:
                pid = row.get("profile_id")
                if not pid or pid not in self._profiles:
                    continue
                prof = self._profiles[pid]
                prof.is_active = bool(row.get("is_active", prof.is_active))
                prof.status = "ACTIVE" if prof.is_active else ("DEFERRED" if pid == "uci_hydraulic_test_bench" else "INACTIVE")
        except Exception as exc:
            # Migration 003 may not be applied on Supabase yet; degrade gracefully.
            logger.debug("platform.dataset_profiles sync skipped: %s", exc)

    def list_profiles(self, include_deferred: bool = True) -> List[DatasetProfile]:
        self._sync_from_supabase()
        profiles = list(self._profiles.values())
        if not include_deferred:
            profiles = [p for p in profiles if p.status != "DEFERRED"]
        return sorted(profiles, key=lambda p: (not p.is_active, p.profile_id))

    def get_profile(self, profile_id: str) -> Optional[DatasetProfile]:
        self._sync_from_supabase()
        return self._profiles.get(profile_id)

    def get_active_profile(self) -> DatasetProfile:
        self._sync_from_supabase()
        for prof in self._profiles.values():
            if prof.is_active:
                return prof
        return self._profiles["metropt3_air_compressor"]

    def get_profile_for_asset(self, asset_id: str, profile_id: Optional[str] = None) -> DatasetProfile:
        if profile_id and profile_id in self._profiles:
            return self._profiles[profile_id]
        lowered = (asset_id or "").lower()
        if lowered in {"hydraulic_rig_01", "ex-204", "bob-018", "ex-117", "ld-032"}:
            return self._profiles["uci_hydraulic_test_bench"]
        if lowered.startswith(("scania", "trk-")):
            return self._profiles["scania_fleet"]
        if lowered.startswith(("well", "petrobras")):
            return self._profiles["petrobras_3w"]
        if lowered.startswith("apu"):
            return self._profiles["metropt3_air_compressor"]
        return self.get_active_profile()

    def activate_profile(self, profile_id: str) -> DatasetProfile:
        if profile_id not in self._profiles:
            raise ValueError(f"Unknown dataset profile: {profile_id}")
        deferred_ids = {"uci_hydraulic_test_bench", "scania_fleet", "petrobras_3w"}
        for pid, prof in self._profiles.items():
            prof.is_active = (pid == profile_id)
            prof.status = "ACTIVE" if prof.is_active else ("DEFERRED" if pid in deferred_ids else "STANDBY")
        if self._supabase:
            try:
                for pid, prof in self._profiles.items():
                    self._supabase.schema("platform").table("dataset_profiles").update(
                        {"is_active": prof.is_active}
                    ).eq("profile_id", pid).execute()
            except Exception as exc:
                logger.debug("Supabase dataset_profiles activation skipped: %s", exc)
        return self._profiles[profile_id]


_profile_service: Optional[DatasetProfileService] = None


def get_dataset_profile_service() -> DatasetProfileService:
    global _profile_service
    if _profile_service is None:
        _profile_service = DatasetProfileService()
    return _profile_service
