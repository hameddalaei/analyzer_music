-- Apply to the SAME database configured in config.ini before running.
ALTER TABLE audio_analysis
ADD COLUMN IF NOT EXISTS tempo_analysis JSONB NOT NULL DEFAULT '{}'::jsonb;
