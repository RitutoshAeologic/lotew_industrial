-- Migration 008: Link BackboneEvent & TransitionRecord to SignalArtifact and previous TransitionRecord

ALTER TABLE industrial.backbone_events
    ADD COLUMN IF NOT EXISTS artifact_id TEXT;

ALTER TABLE industrial.transition_records
    ADD COLUMN IF NOT EXISTS artifact_id TEXT,
    ADD COLUMN IF NOT EXISTS prev_record_id TEXT;
