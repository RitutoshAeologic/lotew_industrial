"""
Plug-and-Play Dataset Profile Registry & Configuration Service.

Allows the same Lotew engine and UI to switch cleanly across industrial datasets
(starting with MetroPT-3 Air Production Unit as active, while preserving
UCI Hydraulic as DEFERRED for backwards test & FK compatibility).
"""

from __future__ import annotations

import logging
import threading
import time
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
    source_type: str = "BUILTIN"
    created_by: Optional[str] = None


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
            "CLIENT-CONFIRMED EPISODES (Apr 18, Jun 5–8 maint. Jun 8 16:00, Jul 15–16 maint. Jul 16 00:00, "
            "plus Feb 1 normal period) & ILLUSTRATIVE MVP RULES: 900s (15 min) configurable Continue Operation TTL, "
            "documented active maintenance hold -> WAIT, LPS treated as operational evidence unless restricted by "
            "ActionStandard, and 4-condition Baseline v2 review (6 windows / 30 min + intervention + inspection + sign-off)."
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
        self._sync_lock = threading.Lock()
        self._last_synced_at: float = 0.0
        self._sync_ttl_seconds: float = 60.0
        self._supabase = None
        settings = get_settings()
        if settings.clean_supabase_url and settings.active_supabase_key:
            try:
                from supabase import create_client
                self._supabase = create_client(settings.clean_supabase_url, settings.active_supabase_key)
            except Exception as exc:
                logger.debug("Supabase client unavailable in DatasetProfileService: %s", exc)

    def _sync_from_supabase(self, force: bool = False) -> None:
        if not self._supabase:
            return
        now = time.monotonic()
        if not force and (now - self._last_synced_at) < self._sync_ttl_seconds:
            return
        with self._sync_lock:
            if not force and (time.monotonic() - self._last_synced_at) < self._sync_ttl_seconds:
                return
            self._sync_from_supabase_unlocked()
            self._last_synced_at = time.monotonic()

    def _sync_from_supabase_unlocked(self) -> None:
        if not self._supabase:
            return
        try:
            res = self._supabase.schema("platform").table("dataset_profiles").select("*").execute()
            for row in res.data or []:
                pid = row.get("profile_id")
                if not pid:
                    continue
                if pid in self._profiles:
                    prof = self._profiles[pid]
                    prof.is_active = bool(row.get("is_active", prof.is_active))
                    prof.status = "ACTIVE" if prof.is_active else ("DEFERRED" if pid in {"uci_hydraulic_test_bench", "scania_fleet", "petrobras_3w"} else str(row.get("status") or "INACTIVE"))
                else:
                    # Dynamically created self-serve CSV profile stored in DB (003+004 columns)
                    raw_channels = row.get("channels_json") or row.get("channels") or []
                    channels: List[ChannelSpec] = []
                    for ch in raw_channels:
                        if isinstance(ch, dict):
                            ch_name = ch.get("channel") or ch.get("name")
                            if not ch_name:
                                continue
                            channels.append(
                                ChannelSpec(
                                    channel=str(ch_name),
                                    label=str(ch.get("label") or ch_name),
                                    unit=str(ch.get("unit") or ""),
                                    component=str(ch.get("component") or "system"),
                                    role=str(ch.get("role") or "primary"),
                                    safe_loaded=ch.get("safe_loaded"),
                                    safe_unloaded=ch.get("safe_unloaded"),
                                    safe_min=ch.get("safe_min"),
                                    safe_max=ch.get("safe_max"),
                                    fault_value=ch.get("fault_value"),
                                )
                            )
                    raw_wc = row.get("window_config_json") or row.get("window_config") or {}
                    wc = WindowConfig(**raw_wc) if isinstance(raw_wc, dict) else WindowConfig()
                    modes = row.get("operating_modes_json") or ["LOADED", "UNLOADED", "OFFLINE"]
                    thresholds = row.get("default_thresholds_json") or {}
                    chart_primary = row.get("chart_primary_channels_json") or [c.channel for c in channels[:2]]
                    std_ids = row.get("action_standard_ids_json") or ["STD-COMP-INSP-v1", "STD-COMP-CONT-v1"]
                    is_active = bool(row.get("is_active", False))
                    self._profiles[pid] = DatasetProfile(
                        profile_id=pid,
                        display_name=row.get("display_name") or pid,
                        asset_class=row.get("asset_class") or "CUSTOM_INDUSTRIAL_MACHINE",
                        adapter_key=row.get("adapter_key") or "dynamic_csv",
                        is_active=is_active,
                        status="ACTIVE" if is_active else str(row.get("status") or "STANDBY"),
                        provisional_status="CUSTOM_USER_DEFINED",
                        provisional_notes=row.get("provisional_notes") or "User-onboarded CSV dataset profile.",
                        channels=channels,
                        operating_modes=list(modes) if isinstance(modes, list) else ["LOADED", "UNLOADED", "OFFLINE"],
                        chart_primary_channels=list(chart_primary) if isinstance(chart_primary, list) else [c.channel for c in channels[:2]],
                        default_thresholds=dict(thresholds) if isinstance(thresholds, dict) else {},
                        window_config=wc,
                        action_standard_ids=list(std_ids) if isinstance(std_ids, list) else ["STD-COMP-INSP-v1", "STD-COMP-CONT-v1"],
                        source_type=str(row.get("source_type") or "CUSTOM_CSV"),
                        created_by=row.get("created_by"),
                    )
        except Exception as exc:
            # Migration 003/004 may not be applied on Supabase yet; degrade gracefully.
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
        metro = self._profiles.get("metropt3_air_compressor")
        if metro and metro.is_active:
            return metro
        for prof in self._profiles.values():
            if prof.is_active:
                return prof
        return self._profiles["metropt3_air_compressor"]

    def get_profile_for_asset(self, asset_id: str, profile_id: Optional[str] = None) -> DatasetProfile:
        self._sync_from_supabase()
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

    def save_custom_profile(self, profile: DatasetProfile, activate: bool = False) -> DatasetProfile:
        """Registers a dynamic user-onboarded CSV dataset profile and persists it to Supabase."""
        profile.source_type = profile.source_type or "CUSTOM_CSV"
        if activate:
            profile.is_active = True
            profile.status = "ACTIVE"
        self._profiles[profile.profile_id] = profile
        if self._supabase:
            try:
                from .supabase_store import get_supabase_workspace_client
                sb = get_supabase_workspace_client()
                sb.upsert_dataset_profile({
                    "profile_id": profile.profile_id,
                    "display_name": profile.display_name,
                    "asset_class": profile.asset_class,
                    "adapter_key": profile.adapter_key,
                    "schema_version": profile.schema_version,
                    "channels_json": [c.model_dump() for c in profile.channels],
                    "operating_modes_json": profile.operating_modes,
                    "default_thresholds_json": profile.default_thresholds,
                    "window_config_json": profile.window_config.model_dump(),
                    "chart_primary_channels_json": profile.chart_primary_channels,
                    "action_standard_ids_json": profile.action_standard_ids,
                    "provisional_notes": profile.provisional_notes or f"Custom CSV profile ({profile.asset_class})",
                    "status": "ACTIVE" if profile.is_active else "STANDBY",
                    "is_active": profile.is_active,
                    "source_type": profile.source_type,
                    "created_by": profile.created_by,
                })
            except Exception as exc:
                logger.warning("Failed persisting custom profile %s: %s", profile.profile_id, exc)
        self._last_synced_at = time.monotonic()
        return profile

    def activate_profile(self, profile_id: str) -> DatasetProfile:
        self._sync_from_supabase()
        if profile_id not in self._profiles:
            raise ValueError(f"Unknown dataset profile: {profile_id}")
        prof = self._profiles[profile_id]
        prof.is_active = True
        prof.status = "ACTIVE"
        if self._supabase:
            try:
                self._supabase.schema("platform").table("dataset_profiles").update(
                    {"is_active": True, "status": "ACTIVE"}
                ).eq("profile_id", profile_id).execute()
            except Exception as exc:
                logger.debug("Supabase dataset_profiles activation skipped: %s", exc)
        self._last_synced_at = time.monotonic()
        return prof

    def deactivate_profile(self, profile_id: str) -> DatasetProfile:
        self._sync_from_supabase()
        if profile_id not in self._profiles:
            raise ValueError(f"Unknown dataset profile: {profile_id}")
        prof = self._profiles[profile_id]
        active_count = sum(1 for p in self._profiles.values() if p.is_active)
        if prof.is_active and active_count <= 1:
            raise RuntimeError("At least one dataset profile must remain active.")
        deferred_ids = {"uci_hydraulic_test_bench", "scania_fleet", "petrobras_3w"}
        next_status = "DEFERRED" if profile_id in deferred_ids else "STANDBY"
        prof.is_active = False
        prof.status = next_status
        if self._supabase:
            try:
                self._supabase.schema("platform").table("dataset_profiles").update(
                    {"is_active": False, "status": next_status}
                ).eq("profile_id", profile_id).execute()
            except Exception as exc:
                logger.debug("Supabase dataset_profiles deactivation skipped: %s", exc)
        self._last_synced_at = time.monotonic()
        return prof


_profile_service: Optional[DatasetProfileService] = None


def get_dataset_profile_service() -> DatasetProfileService:
    global _profile_service
    if _profile_service is None:
        _profile_service = DatasetProfileService()
    return _profile_service
