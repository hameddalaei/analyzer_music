-- Apply once to an existing database before running analyzer.py.
ALTER TABLE audio_analysis
    ADD COLUMN IF NOT EXISTS time_signature TEXT,
    ADD COLUMN IF NOT EXISTS time_signature_confidence DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS meter_analysis JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE INDEX IF NOT EXISTS audio_analysis_time_signature_idx
    ON audio_analysis (time_signature);
