-- Apply once: psql "$DATABASE_URL" -f schema.sql
CREATE TABLE IF NOT EXISTS audio_analysis (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_path TEXT NOT NULL UNIQUE,
    file_name TEXT NOT NULL,
    file_size BIGINT NOT NULL CHECK (file_size >= 0),
    file_mtime DOUBLE PRECISION NOT NULL,
    duration_seconds DOUBLE PRECISION,
    key_name TEXT,
    key_confidence DOUBLE PRECISION,
    tempo_bpm INTEGER,
    time_signature TEXT,
    time_signature_confidence DOUBLE PRECISION,
    meter_analysis JSONB NOT NULL DEFAULT '{}'::jsonb,
    tempo_analysis JSONB NOT NULL DEFAULT '{}'::jsonb,
    beat_timestamps JSONB NOT NULL DEFAULT '[]'::jsonb,
    onset_sequence JSONB NOT NULL DEFAULT '[]'::jsonb,
    analyzed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audio_analysis_key_idx ON audio_analysis (key_name);
CREATE INDEX IF NOT EXISTS audio_analysis_tempo_idx ON audio_analysis (tempo_bpm);
CREATE INDEX IF NOT EXISTS audio_analysis_time_signature_idx ON audio_analysis (time_signature);
