-- ============================================================================
-- LOTEW INDUSTRIAL - METROPT-3 OPERATING CONTEXT, PROFILES & TTL EXPIRY MIGRATION
-- Version: 003
-- ============================================================================
-- Additive, idempotent migration enabling dataset-agnostic profiles,
-- compressor operating context classification, Two-Stage BL-v2 maturation,
-- automatic TTL expiry (append-only via supersedes_decision_id + read-only view),
-- and tri-timestamp fidelity (documented_time, event_time, ingestion_time, available_time).
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Dataset Profile Registry (Plug-and-Play Machine & Sensor Definitions)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS platform.dataset_profiles (
    profile_id              TEXT PRIMARY KEY,
    display_name            TEXT NOT NULL,
    asset_class             TEXT NOT NULL,
    adapter_key             TEXT NOT NULL,
    schema_version          TEXT NOT NULL DEFAULT 'canonical_observation.v1',
    channels_json           JSONB NOT NULL DEFAULT '[]'::jsonb,
    operating_modes_json    JSONB NOT NULL DEFAULT '[]'::jsonb,
    default_thresholds_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    window_config_json      JSONB NOT NULL DEFAULT '{}'::jsonb,
    provisional_notes       TEXT,
    is_active               BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO platform.dataset_profiles (
    profile_id,
    display_name,
    asset_class,
    adapter_key,
    channels_json,
    operating_modes_json,
    default_thresholds_json,
    window_config_json,
    provisional_notes,
    is_active
) VALUES
(
    'metropt3_air_compressor',
    'MetroPT-3 Air Production Unit (APU)',
    'AIR_COMPRESSOR',
    'metropt3',
    '[
        {"channel": "TP2", "label": "Compressor Outlet Pressure", "unit": "bar", "role": "primary", "safe_loaded": [7.5, 9.5], "safe_unloaded": [-0.1, 1.5]},
        {"channel": "TP3", "label": "Pneumatic Panel Pressure", "unit": "bar", "role": "primary", "safe_loaded": [7.5, 10.5]},
        {"channel": "H1", "label": "Cyclone Separator Discharge Pressure", "unit": "bar", "role": "secondary"},
        {"channel": "DV_pressure", "label": "Dryer Valve Pressure Drop", "unit": "bar", "role": "primary", "safe_loaded": [-0.05, 0.5]},
        {"channel": "Reservoirs", "label": "Air Tank Outlet Pressure", "unit": "bar", "role": "primary", "safe_loaded": [7.5, 10.5]},
        {"channel": "Oil_temperature", "label": "Compressor Oil Temperature", "unit": "degC", "role": "primary", "safe_max": 75.0},
        {"channel": "Motor_current", "label": "3-Phase Motor Current", "unit": "A", "role": "primary", "safe_loaded": [5.0, 8.8], "safe_unloaded": [3.5, 4.9]},
        {"channel": "COMP", "label": "Intake Valve (0=LOADED, 1=UNLOADED)", "unit": "bool", "role": "state"},
        {"channel": "DV_eletric", "label": "Dryer Valve Solenoid Signal (raw DV_eletric)", "unit": "bool", "role": "state"},
        {"channel": "Towers", "label": "Dryer Tower Toggle", "unit": "bool", "role": "state"},
        {"channel": "MPG", "label": "Air Intake Start Flag", "unit": "bool", "role": "state"},
        {"channel": "LPS", "label": "Low Pressure Switch Alert (1=FAULT)", "unit": "bool", "role": "wait_flag", "fault_value": 1},
        {"channel": "Pressure_switch", "label": "Dryer Discharge Switch", "unit": "bool", "role": "state"},
        {"channel": "Oil_level", "label": "Low Oil Level Indicator (0=LOW_OIL_ALERT, 1=OK)", "unit": "bool", "role": "wait_flag", "fault_value": 0},
        {"channel": "Caudal_impulses", "label": "Air Flow Pulse Count", "unit": "pulses", "role": "secondary"}
    ]'::jsonb,
    '["LOADED", "UNLOADED", "OFFLINE", "SENSOR_GAP"]'::jsonb,
    '{
        "tp2_loaded_min_bar": 7.5,
        "tp3_loaded_min_bar": 7.5,
        "oil_temp_max_c": 75.0,
        "motor_current_loaded_max_a": 9.0,
        "dv_pressure_loaded_leak_max_bar": 1.0,
        "default_ttl_seconds": 900,
        "provisional_status": "PROVISIONAL_ILLUSTRATIVE"
    }'::jsonb,
    '{
        "sampling_interval_seconds": 10,
        "window_duration_seconds": 300,
        "replay_point_resolution_seconds": 10,
        "gap_threshold_seconds": 60,
        "stale_ttl_seconds": 900
    }'::jsonb,
    'PROVISIONAL_ILLUSTRATIVE: Selected episodes (Apr 18, May 29, Jun 5-8 2020), 15m TTL, STD-COMP-* rules, and 6-window BL-v2 maturation await final client confirmation.',
    TRUE
),
(
    'uci_hydraulic_test_bench',
    'UCI Hydraulic Test Bench (Deferred)',
    'HYDRAULIC_RIG',
    'hydraulic',
    '[
        {"channel": "PS1", "label": "Primary Pump Pressure", "unit": "bar", "role": "primary"},
        {"channel": "FS1", "label": "Main Circuit Flow Rate", "unit": "L/min", "role": "primary"},
        {"channel": "TS1", "label": "Oil Temperature upstream Cooler", "unit": "degC", "role": "secondary"},
        {"channel": "VS1", "label": "Pump Vibration Level", "unit": "mm/s", "role": "secondary"}
    ]'::jsonb,
    '["STEADY_CYCLE"]'::jsonb,
    '{"ps1_min_bar": 146.0, "fs1_min_lmin": 18.0, "default_ttl_seconds": 600}'::jsonb,
    '{"sampling_interval_seconds": 1, "window_duration_seconds": 60, "gap_threshold_seconds": 10, "stale_ttl_seconds": 600}'::jsonb,
    'Deferred legacy benchmark kept inactive for schema/test compatibility.',
    FALSE
),
(
    'scania_fleet',
    'SCANIA Component X Fleet (Deferred)',
    'COMMERCIAL_TRUCK',
    'csv',
    '[
        {"channel": "Spec_Air_Pressure", "label": "Air System Supply Histogram", "unit": "bar", "role": "primary"},
        {"channel": "Engine_Temp_Hist", "label": "Engine Thermal Histogram", "unit": "degC", "role": "secondary"}
    ]'::jsonb,
    '["HIGHWAY_CRUISE", "IDLE", "WORKSHOP_HOLD"]'::jsonb,
    '{"default_ttl_seconds": 3600}'::jsonb,
    '{"sampling_interval_seconds": 60, "window_duration_seconds": 3600, "replay_point_resolution_seconds": 60, "gap_threshold_seconds": 300, "stale_ttl_seconds": 3600}'::jsonb,
    'Deferred commercial truck fleet profile registered for plug-and-play multi-dataset switching.',
    FALSE
),
(
    'petrobras_3w',
    'Petrobras 3W Offshore Wells (Deferred)',
    'OFFSHORE_WELL',
    'csv',
    '[
        {"channel": "P_PDG", "label": "Downhole Gauge Pressure", "unit": "bar", "role": "primary"},
        {"channel": "P_TPT", "label": "Temperature/Pressure Transducer", "unit": "bar", "role": "primary"},
        {"channel": "T_TPT", "label": "Subsea Wellhead Temperature", "unit": "degC", "role": "secondary"}
    ]'::jsonb,
    '["STEADY_FLOW", "SHUT_IN", "TRANSIENT_EVENT"]'::jsonb,
    '{"default_ttl_seconds": 900}'::jsonb,
    '{"sampling_interval_seconds": 1, "window_duration_seconds": 300, "replay_point_resolution_seconds": 10, "gap_threshold_seconds": 60, "stale_ttl_seconds": 900}'::jsonb,
    'Deferred offshore oil & gas well transient dataset registered for plug-and-play multi-dataset switching.',
    FALSE
)
ON CONFLICT (profile_id) DO UPDATE SET
    display_name = EXCLUDED.display_name,
    channels_json = EXCLUDED.channels_json,
    operating_modes_json = EXCLUDED.operating_modes_json,
    default_thresholds_json = EXCLUDED.default_thresholds_json,
    window_config_json = EXCLUDED.window_config_json,
    provisional_notes = EXCLUDED.provisional_notes,
    updated_at = now();

-- ----------------------------------------------------------------------------
-- 2. Extend Existing Tables (Idempotent ALTER TABLE Statements)
-- ----------------------------------------------------------------------------
ALTER TABLE industrial.assets
    ADD COLUMN IF NOT EXISTS profile_id TEXT REFERENCES platform.dataset_profiles(profile_id),
    ADD COLUMN IF NOT EXISTS operating_context TEXT,
    ADD COLUMN IF NOT EXISTS last_telemetry_at TIMESTAMPTZ;

ALTER TABLE industrial.evidence_streams
    ADD COLUMN IF NOT EXISTS operating_context TEXT,
    ADD COLUMN IF NOT EXISTS documented_time TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS causal_replay_time TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS availability_basis TEXT,
    ADD COLUMN IF NOT EXISTS profile_id TEXT;

ALTER TABLE industrial.decisions
    ADD COLUMN IF NOT EXISTS record_id TEXT UNIQUE,
    ADD COLUMN IF NOT EXISTS documented_time TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS operating_context TEXT,
    ADD COLUMN IF NOT EXISTS superseded_by_expiry BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS supersedes_decision_id TEXT,
    ADD COLUMN IF NOT EXISTS evidence_state_json JSONB DEFAULT '{}'::jsonb;

-- A06 Realignment: authority_score must never act as a verdict substitute
ALTER TABLE industrial.decisions
    ALTER COLUMN authority_score DROP NOT NULL,
    ALTER COLUMN authority_score SET DEFAULT NULL;

CREATE INDEX IF NOT EXISTS idx_decisions_expires_at
    ON industrial.decisions (asset_id, verdict, expires_at);

ALTER TABLE industrial.baseline_versions
    ADD COLUMN IF NOT EXISTS clean_active_windows INTEGER DEFAULT 0,
    ADD COLUMN IF NOT EXISTS required_active_windows INTEGER DEFAULT 6,
    ADD COLUMN IF NOT EXISTS signoff_actor TEXT,
    ADD COLUMN IF NOT EXISTS signoff_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS maturation_stage TEXT DEFAULT 'NOT_STARTED';

ALTER TABLE industrial.action_standards
    ADD COLUMN IF NOT EXISTS profile_id TEXT,
    ADD COLUMN IF NOT EXISTS evaluation_rules_json JSONB DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS provisional_status TEXT DEFAULT 'CONFIRMED';

-- ----------------------------------------------------------------------------
-- 3. Read-Only Effective Verdict View (Append-Only Expiry Derivation - A09 Safe)
-- ----------------------------------------------------------------------------
-- Never mutates sealed industrial.decisions rows. Effective expiry is derived
-- either from a superseding appended GET_MORE_EVIDENCE row OR elapsed expires_at.
CREATE OR REPLACE VIEW industrial.v_decisions_effective AS
SELECT
    d.*,
    COALESCE(
        EXISTS (
            SELECT 1 FROM industrial.decisions s
            WHERE s.supersedes_decision_id = d.record_id
               OR s.supersedes_decision_id = d.id::text
        ),
        FALSE
    ) AS has_superseding_row,
    (
        d.verdict = 'ACT'
        AND d.expires_at IS NOT NULL
        AND d.expires_at < now()
    ) AS is_ttl_expired,
    CASE
        WHEN d.verdict = 'ACT'
             AND d.expires_at IS NOT NULL
             AND d.expires_at < now()
        THEN 'GET_MORE_EVIDENCE'
        ELSE d.verdict
    END AS effective_verdict
FROM industrial.decisions d;

-- ----------------------------------------------------------------------------
-- 4. Permissions & RLS Policies
-- ----------------------------------------------------------------------------
ALTER TABLE platform.dataset_profiles ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_all_dataset_profiles ON platform.dataset_profiles;
CREATE POLICY service_all_dataset_profiles ON platform.dataset_profiles
    FOR ALL USING (true) WITH CHECK (true);

GRANT SELECT ON platform.dataset_profiles TO industrial_app_role, claim_replay_role;
GRANT SELECT ON industrial.v_decisions_effective TO industrial_app_role, claim_replay_role;
