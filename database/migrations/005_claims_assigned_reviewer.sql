-- 005_claims_assigned_reviewer.sql
-- Adds dedicated nullable assigned_reviewer_email column on industrial.claims
-- for optional adjuster-level scoping within an assigned insurer organization.

ALTER TABLE industrial.claims
    ADD COLUMN IF NOT EXISTS assigned_reviewer_email TEXT NULL;

CREATE INDEX IF NOT EXISTS idx_claims_assigned_reviewer_email
    ON industrial.claims (assigned_insurer_id, assigned_reviewer_email)
    WHERE assigned_reviewer_email IS NOT NULL;
