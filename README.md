Audio analysis to PostgreSQL
============================

Project layout
--------------
The executable Python files and runtime configuration stay in the project root
so the existing commands continue to work. Supporting files are grouped here:

    database/                 PostgreSQL schema and migrations
    docs/                     Guides and generated Persian documentation
    scripts/                  Documentation and maintenance scripts
    logs/                     Runtime log files

The scanner recursively finds MP3, WAV, FLAC, M4A, AAC, OGG and OPUS files,
estimates musical key, tempo, beat times, onset/rhythm events and a heuristic
time signature, then upserts
one row per absolute file path into PostgreSQL. Estimates are approximate and
vary with recording quality, tuning, meter, and musical content.

Requirements
------------
Python 3.10 or newer and PostgreSQL. Install Python dependencies:

    python -m pip install -r requirements.txt

Configuration
-------------
Edit config.ini before running. The [scan] section contains the recursive root
and analysis segment length; [postgresql] contains the psycopg connection URL.
The [logging] section controls the log level, log file, maximum file size and
number of rotated backups. Logs are written to both console and a rotating file
with timestamps and severity levels. Relative log paths use the current working
directory. Keep database credentials private and do not commit real secrets.

The supplied config.ini contains example values; replace the root and database
URL with values appropriate to your environment. Apply `database/schema.sql` once using
psql or your migration process:

    psql 'postgresql://user:password@localhost:5432/music' -f database/schema.sql
    python analyzer.py

For the Persian end-to-end setup and Docker instructions, see `docs/persian_guide.pdf`.
Docker users can copy `.env.example` to `.env`, set `MUSIC_DIR` and
`DATABASE_URL`, then run:

    docker compose up --build

The Docker image deliberately does not copy config.ini; provide DATABASE_URL
through the environment so local credentials are not embedded in the image.

Docker and CI/CD
----------------
Build and run the analyzer locally with Docker Compose:

    docker compose up --build

The GitHub Actions workflow in `.github/workflows/ci-cd.yml` installs Python
dependencies, compiles the analyzer modules, and builds the Docker image for
pull requests and pushes. A push to `main` or `master`, or a version tag such
as `v1.0.0`, also publishes the image to GitHub Container Registry.

After publishing, pull the image with:

    docker pull ghcr.io/OWNER/REPOSITORY:latest

For an existing database, apply `database/migrations/migration_time_signature.sql` before running
the updated analyzer. Existing rows are preserved; use `--force` to reanalyze
unchanged files and populate their time signature fields.
Unchanged rows with a null time_signature and a missing or older meter-analysis
version are also automatically retried on the next normal scan. If the current
analysis still finds insufficient or ambiguous rhythmic evidence, the column
remains null and meter_analysis records the attempt and candidate scores.
Apply `database/migrations/migration_tempo_integer.sql` once to convert the existing tempo_bpm
column to INTEGER; existing decimal values are rounded to the nearest BPM.

Command-line --root overrides the configured root. DATABASE_URL and MUSIC_ROOT
environment variables are also supported, taking precedence over config values;
CLI --root takes precedence over MUSIC_ROOT. A different INI file can be selected
with --config:

    python analyzer.py --config /path/to/config.ini
    python analyzer.py --root /path/to/other/music --force
    python analyzer.py --analysis-seconds 900

Options and behavior
-------------------
Without --force, a file is skipped when its recorded byte size and modification
time match the database row. --force reanalyzes all supported files. Errors are
logged per file and do not stop later files; the process exits nonzero if any
file failed. Database connection/scan errors also produce a nonzero exit.

The default analysis decodes at most the first 600 seconds (mono, 22050 Hz)
to bound memory use; set [scan] analysis_seconds or use --analysis-seconds to
change this. File duration is read from soundfile metadata or ffprobe where
possible. Compressed formats may require FFmpeg/ffprobe installed and available
on PATH. Install FFmpeg if relevant files fail to decode in your environment.

Key uses mean chroma and Krumhansl-Schmuckler major/minor profiles. The stored
key_confidence is the correlation margin over the second-best key, not a
calibrated probability. Tempo and beat tracking and onset peaks are estimates.
beat_timestamps and onset_sequence are JSON arrays in seconds relative to the
start of the analyzed segment. onset_sequence entries contain time and
normalized onset strength; this is an onset event sequence, not symbolic note
transcription or a full score.

Database
--------
audio_analysis has a unique absolute file_path, file metadata, duration,
key/confidence, tempo, time_signature, its heuristic confidence/report, JSONB
beat and onset arrays, and analyzed_at. A null time_signature means the
available beat accents did not support a confident choice among common meters.
tempo_bpm is stored as an integer rounded to the nearest BPM; internal beat
tracking retains fractional precision. upsert is performed in a transaction
per file. Schema changes should be managed through your normal migration workflow.
