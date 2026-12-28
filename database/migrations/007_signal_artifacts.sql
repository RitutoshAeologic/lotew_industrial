-- Migration 007: Industrial SignalArtifact Handoff Table (Fusion Engine -> Backbone)

CREATE TABLE IF NOT EXISTS industrial.signal_artifacts (
    artifact_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    profile_id TEXT NOT NULL DEFAULT 'metropt3_air_compressor',
    cycle_id INTEGER NOT NULL,
    operating_context TEXT,
    event_time TIMESTAMPTZ NOT NULL,
    ingestion_time TIMESTAMPTZ,
    available_time TIMESTAMPTZ NOT NULL,
    measurements JSONB NOT NULL DEFAULT '{}'::jsonb,
    usable_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
    fault_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
    cleanup_audit_ref TEXT,
    cleanup_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_deltas JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_transition_preserved BOOLEAN NOT NULL DEFAULT TRUE,
    baseline_ref TEXT,
    baseline_status TEXT NOT NULL DEFAULT 'UNVERIFIED_STABILITY',
    baseline_context JSONB,
    quality_status TEXT NOT NULL DEFAULT 'ACCEPTED',
    payload_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, asset_id, cycle_id)
);

GRANT SELECT, INSERT, UPDATE, DELETE ON industrial.signal_artifacts TO service_role, authenticated;
