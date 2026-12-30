-- Apply once to an existing database to store tempo_bpm as a whole BPM.
-- Existing decimal BPM values are rounded to the nearest integer.
ALTER TABLE audio_analysis
    ALTER COLUMN tempo_bpm TYPE INTEGER
    USING CASE
        WHEN tempo_bpm IS NULL THEN NULL
        ELSE round(tempo_bpm::numeric)::integer
    END;
