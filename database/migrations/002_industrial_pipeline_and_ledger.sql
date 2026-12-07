-- Migration 002: Complete Industrial 8-Stage Pipeline & Immutable Ledger Tables
-- Covers: rejected_artifacts, accepted_artifacts, cleanup_audit, backbone_events,
--         transition_records, baseline_versions, spin_results, action_standards, linked_events, claims

CREATE TABLE IF NOT EXISTS industrial.accepted_artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    cycle_id INTEGER NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACCEPTED',
    usable_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, asset_id, cycle_id)
);

CREATE TABLE IF NOT EXISTS industrial.rejected_artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    cycle_id INTEGER NOT NULL,
    rejection_reason TEXT NOT NULL,
    fault_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.cleanup_audit (
    audit_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    cycle_id INTEGER NOT NULL,
    clamped_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_transition_preserved BOOLEAN NOT NULL DEFAULT TRUE,
    raw_deltas JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.backbone_events (
    event_id TEXT PRIMARY KEY,
    prev_event_id TEXT REFERENCES industrial.backbone_events(event_id),
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    cycle_id INTEGER NOT NULL,
    event_time TIMESTAMPTZ NOT NULL,
    available_time TIMESTAMPTZ NOT NULL,
    measurements JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.transition_records (
    transition_id TEXT PRIMARY KEY,
    backbone_event_id TEXT NOT NULL REFERENCES industrial.backbone_events(event_id),
    from_cycle INTEGER,
    to_cycle INTEGER NOT NULL,
    delta_vs_previous JSONB NOT NULL,
    slew_rate_per_sec JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.baseline_versions (
    baseline_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    baseline_origin TEXT NOT NULL,
    operating_regime TEXT NOT NULL,
    baseline_version TEXT NOT NULL,
    maturity_status TEXT NOT NULL,
    validity_status TEXT NOT NULL,
    drift_status TEXT NOT NULL DEFAULT 'UNKNOWN',
    stable_cycles_observed INTEGER NOT NULL DEFAULT 0,
    independently_verified BOOLEAN NOT NULL DEFAULT FALSE,
    representation JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.spin_results (
    spin_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    cycle_id INTEGER NOT NULL,
    measured_state TEXT NOT NULL,
    state_confidence DOUBLE PRECISION NOT NULL,
    independent_sources_count INTEGER NOT NULL,
    evaluator_outputs JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.action_standards (
    standard_id TEXT NOT NULL,
    version TEXT NOT NULL,
    proposed_action TEXT NOT NULL,
    required_channels JSONB NOT NULL,
    freshness_max_cycles INTEGER NOT NULL,
    freshness_ttl_seconds INTEGER NOT NULL,
    requires_independent_inspection BOOLEAN NOT NULL DEFAULT FALSE,
    requires_verified_baseline BOOLEAN NOT NULL DEFAULT FALSE,
    rule_source TEXT NOT NULL,
    PRIMARY KEY (standard_id, version)
);

CREATE TABLE IF NOT EXISTS industrial.linked_events (
    event_id TEXT PRIMARY KEY,
    record_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail TEXT NOT NULL,
    recorded_by TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS industrial.claims (
    claim_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    rental_party TEXT NOT NULL,
    component_name TEXT NOT NULL,
    amount_demo_usd DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL DEFAULT 'Submitted · under insurer review',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

