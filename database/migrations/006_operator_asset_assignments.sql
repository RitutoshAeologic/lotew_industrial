-- 006_operator_asset_assignments.sql
-- Maps Rental Tenant Fleet Operators to explicitly assigned assets within their tenant.
-- Preserves Option A demo default: APU-TRN-01 and APU-TRN-02 assigned to Sofia Almeida (operator@metro-ops.example.test);
-- APU-TRN-03 and APU-TRN-04 remain unassigned until Rental Tenant Manager assigns them.

CREATE TABLE IF NOT EXISTS industrial.operator_asset_assignments (
    tenant_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    operator_email TEXT NOT NULL,
    assigned_by TEXT NOT NULL,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (asset_id, operator_email)
);

CREATE INDEX IF NOT EXISTS idx_operator_asset_assignments_tenant_op
    ON industrial.operator_asset_assignments (tenant_id, operator_email);

INSERT INTO industrial.operator_asset_assignments (tenant_id, asset_id, operator_email, assigned_by)
VALUES
    ('metro_porto', 'APU-TRN-01', 'operator@metro-ops.example.test', 'yard@metro-porto.example.test'),
    ('metro_porto', 'APU-TRN-02', 'operator@metro-ops.example.test', 'yard@metro-porto.example.test')
ON CONFLICT (asset_id, operator_email) DO NOTHING;
