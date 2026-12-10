-- Migration 004: Authentication, Role Isolation, Claim Incident Scoping & Dynamic Dataset Profiles
-- Idempotent PostgreSQL / Supabase migration. Preserves existing schemas, append-only tables, and cryptographic integrity.

-- 1. Ensure Platform Internal & Sample Insurer Organization Tenants Exist
INSERT INTO platform.tenants (tenant_id, name, domain, status, metadata)
VALUES
    ('lotew_platform', 'Lotew Platform Administration', 'PLATFORM_GOVERNANCE', 'ACTIVE', '{"industry":"Platform Governance","role":"admin"}'::jsonb),
    ('INS-METRO-01', 'Transit Equipment Insurer', 'EQUIPMENT_INSURANCE', 'ACTIVE', '{"industry":"Equipment Insurance","role":"insurer"}'::jsonb),
    ('INS-IBERIA-02', 'Iberian Rail Underwriters', 'RAIL_UNDERWRITING', 'ACTIVE', '{"industry":"Rail & Fleet Underwriting","role":"insurer"}'::jsonb),
    ('INS-EURO-03', 'EuroTransit Risk Assurance', 'TRANSIT_RISK_ASSURANCE', 'ACTIVE', '{"industry":"Transit Risk Assurance","role":"insurer"}'::jsonb)
ON CONFLICT (tenant_id) DO UPDATE SET
    name = EXCLUDED.name,
    domain = EXCLUDED.domain,
    status = EXCLUDED.status,
    metadata = COALESCE(platform.tenants.metadata, '{}'::jsonb) || EXCLUDED.metadata;

-- 2. Extend platform.users_roles for Invite-Only Auth, Scope Isolation, and Insurer Scoping
ALTER TABLE platform.users_roles
    ADD COLUMN IF NOT EXISTS email TEXT,
    ADD COLUMN IF NOT EXISTS full_name TEXT,
    ADD COLUMN IF NOT EXISTS password_hash TEXT,
    ADD COLUMN IF NOT EXISTS user_scope TEXT NOT NULL DEFAULT 'TENANT_SCOPED',
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'ACTIVE',
    ADD COLUMN IF NOT EXISTS insurer_org_id TEXT,
    ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Backfill email/full_name/user_scope from legacy JSONB permissions if present
UPDATE platform.users_roles
SET
    email = COALESCE(
        email,
        CASE WHEN jsonb_typeof(permissions) = 'object' THEN NULLIF(permissions->>'email', '') END,
        user_id
    ),
    full_name = COALESCE(
        full_name,
        CASE WHEN jsonb_typeof(permissions) = 'object' THEN NULLIF(permissions->>'name', '') END,
        user_id
    ),
    user_scope = CASE
        WHEN role = 'admin' THEN 'PLATFORM_INTERNAL'
        ELSE 'TENANT_SCOPED'
    END,
    status = COALESCE(
        CASE WHEN jsonb_typeof(permissions) = 'object' THEN NULLIF(UPPER(permissions->>'status'), '') END,
        status,
        'ACTIVE'
    ),
    insurer_org_id = COALESCE(
        insurer_org_id,
        CASE WHEN jsonb_typeof(permissions) = 'object' THEN NULLIF(permissions->>'insurer_org_id', '') END
    )
WHERE email IS NULL OR full_name IS NULL OR updated_at IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_roles_email_unique
    ON platform.users_roles (LOWER(email))
    WHERE email IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_users_roles_scope_role
    ON platform.users_roles (user_scope, role, tenant_id);

-- 3. Invite-Only Onboarding Tokens
CREATE TABLE IF NOT EXISTS platform.user_invites (
    invite_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL,
    tenant_id TEXT NOT NULL REFERENCES platform.tenants(tenant_id) ON DELETE CASCADE,
    user_scope TEXT NOT NULL DEFAULT 'TENANT_SCOPED',
    insurer_org_id TEXT,
    insurer_org_name TEXT,
    invited_by_email TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING',
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_invites_email_status
    ON platform.user_invites (LOWER(email), status);

-- 4. Password Reset Tokens
CREATE TABLE IF NOT EXISTS platform.password_resets (
    reset_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_password_resets_email_status
    ON platform.password_resets (LOWER(email), status);

-- 5. Extend industrial.claims with Explicit Incident Windows & Insurer Assignment
ALTER TABLE industrial.claims
    ADD COLUMN IF NOT EXISTS incident_start_time TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS incident_end_time TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS lead_in_hours INTEGER NOT NULL DEFAULT 24,
    ADD COLUMN IF NOT EXISTS assigned_insurer_id TEXT,
    ADD COLUMN IF NOT EXISTS assigned_insurer_name TEXT,
    ADD COLUMN IF NOT EXISTS baseline_id TEXT,
    ADD COLUMN IF NOT EXISTS replay_scope TEXT NOT NULL DEFAULT 'CLAIM_WINDOW_ONLY';

CREATE INDEX IF NOT EXISTS idx_claims_insurer_asset
    ON industrial.claims (assigned_insurer_id, asset_id, incident_start_time);

-- 6. Extend platform.dataset_profiles for Custom Self-Serve CSV Profiles
ALTER TABLE platform.dataset_profiles
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'STANDBY',
    ADD COLUMN IF NOT EXISTS chart_primary_channels_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS action_standard_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS source_type TEXT NOT NULL DEFAULT 'BUILTIN',
    ADD COLUMN IF NOT EXISTS created_by TEXT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- 7. Tighten Row-Level Security Policies on New & Auth Tables
ALTER TABLE platform.user_invites ENABLE ROW LEVEL SECURITY;
ALTER TABLE platform.password_resets ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_all_user_invites ON platform.user_invites;
CREATE POLICY service_all_user_invites ON platform.user_invites
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS service_all_password_resets ON platform.password_resets;
CREATE POLICY service_all_password_resets ON platform.password_resets
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

-- Tighten tenant/insurer scoping for authenticated postgREST JWT access
DROP POLICY IF EXISTS auth_read_own_invites ON platform.user_invites;
CREATE POLICY auth_read_own_invites ON platform.user_invites
    FOR SELECT
    TO authenticated
    USING (
        tenant_id = (auth.jwt() ->> 'tenant_id')
        OR LOWER(email) = LOWER(COALESCE(auth.jwt() ->> 'email', ''))
        OR (auth.jwt() ->> 'role') = 'admin'
    );

DROP POLICY IF EXISTS auth_read_scoped_claims ON industrial.claims;
CREATE POLICY auth_read_scoped_claims ON industrial.claims
    FOR SELECT
    TO authenticated
    USING (
        (auth.jwt() ->> 'role') = 'admin'
        OR (
            (auth.jwt() ->> 'role') = 'insurer'
            AND assigned_insurer_id = (auth.jwt() ->> 'insurer_org_id')
        )
        OR (
            (auth.jwt() ->> 'role') <> 'insurer'
            AND tenant_id = (auth.jwt() ->> 'tenant_id')
        )
    );
