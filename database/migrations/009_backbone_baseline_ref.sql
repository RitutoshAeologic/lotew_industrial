-- Migration 009: Store baseline_ref directly on industrial.backbone_events for single-table lookups

ALTER TABLE industrial.backbone_events
    ADD COLUMN IF NOT EXISTS baseline_ref TEXT;
