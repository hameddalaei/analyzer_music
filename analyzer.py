#!/usr/bin/env python3
"""Recursive audio analyzer with PostgreSQL persistence."""
from __future__ import annotations

import argparse
import configparser
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import shutil
import subprocess
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import psycopg
from psycopg.types.json import Jsonb
from tempo_analysis import estimate_tempo, HOP
from meter_analysis import estimate_time_signature, VERSION as METER_ANALYSIS_VERSION

LOG = logging.getLogger("music_analyzer")
DEFAULT_CONFIG = Path(__file__).with_name("config.ini")
SUPPORTED = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
# Standard Krumhansl-Kessler key profiles, ordered C through B.
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
PITCH_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def audio_duration(path: Path) -> float | None:
    """Get full-file duration without decoding; ffprobe is an optional fallback."""
    try:
        import soundfile as sf
        with sf.SoundFile(str(path)) as f:
            return float(len(f) / f.samplerate)
    except Exception:
        if shutil.which("ffprobe"):
            try:
                result = subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                    capture_output=True, text=True, timeout=30, check=True,
                )
                return float(result.stdout.strip())
            except Exception as exc:
                LOG.debug("Could not read duration for %s: %s", path, exc)
        return None


def key_estimate(y: np.ndarray, sr: int) -> tuple[str | None, float | None]:
    chroma = librosa.feature.chroma_stft(y=y, sr=sr)
    profile = np.mean(chroma, axis=1)
    if not np.all(np.isfinite(profile)) or float(np.std(profile)) < 1e-8:
        return None, None
    candidates: list[tuple[float, str]] = []
    for mode, template in (("major", MAJOR), ("minor", MINOR)):
        for shift in range(12):
            rotated = np.roll(template, shift)
            corr = np.corrcoef(profile, rotated)[0, 1]
            if np.isfinite(corr):
                candidates.append((float(corr), f"{PITCH_NAMES[shift]} {mode}"))
    candidates.sort(reverse=True)
    if not candidates:
        return None, None
    # Confidence is the nonnegative margin over the runner-up (correlation scale).
    confidence = max(0.0, candidates[0][0] - candidates[1][0])
    return candidates[0][1], confidence


def load_audio(path: Path, max_seconds: float, sr: int = 22050) -> tuple[np.ndarray, int]:
    """Load audio with librosa first, then decode directly through FFmpeg."""
    librosa_error: Exception | None = None
    try:
        # librosa may emit deprecated audioread fallback warnings before failing.
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=UserWarning, module=r"librosa\..*")
            warnings.filterwarnings("ignore", category=FutureWarning, module=r"librosa\..*")
            y, loaded_sr = librosa.load(str(path), sr=sr, mono=True, duration=max_seconds)
        if y.size:
            return np.asarray(y, dtype=np.float32), int(loaded_sr)
        raise ValueError("librosa returned no samples")
    except Exception as exc:
        librosa_error = exc
        LOG.debug("librosa decode failed for %s: %s", path, exc)

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        command = [ffmpeg, "-nostdin", "-v", "error", "-i", str(path), "-f", "s16le",
                   "-acodec", "pcm_s16le", "-ac", "1", "-ar", str(sr), "-t", str(max_seconds), "-"]
        try:
            result = subprocess.run(command, capture_output=True, timeout=max(60, max_seconds + 30), check=False)
            if result.returncode != 0:
                detail = result.stderr.decode("utf-8", errors="replace").strip()
                raise RuntimeError(detail or f"ffmpeg exited with status {result.returncode}")
            if not result.stdout or len(result.stdout) % 2:
                raise ValueError("ffmpeg returned no or malformed PCM samples")
            y = np.frombuffer(result.stdout, dtype="<i2").astype(np.float32) / 32768.0
            if not y.size:
                raise ValueError("ffmpeg returned no samples")
            return y, sr
        except Exception as ffmpeg_error:
            LOG.warning("Could not decode %s with librosa or ffmpeg: %s; librosa: %s",
                        path, ffmpeg_error, librosa_error)
            raise RuntimeError(f"audio decoding failed for {path}; see the warning above") from ffmpeg_error

    LOG.warning("Could not decode %s: librosa failed and ffmpeg is not installed/on PATH; install FFmpeg (dnf install ffmpeg or apt install ffmpeg)", path)
    raise RuntimeError(f"audio decoding failed for {path}; install FFmpeg") from librosa_error


def analyze(path: Path, max_analysis_seconds: float) -> dict[str, Any]:
    duration = audio_duration(path)
    y, sr = load_audio(path, max_analysis_seconds)
    if y.size == 0:
        raise ValueError("audio decoder returned no samples")
    key_name, key_confidence = key_estimate(y, sr)
    tempo_bpm, beat_times, onset_env, tempo_report = estimate_tempo(y, sr)
    time_signature, meter_confidence, meter_report = estimate_time_signature(beat_times, onset_env, sr)
    tempo_report["full_duration_seconds"] = duration
    tempo_report["coverage_fraction"] = min(1.0, len(y) / sr / duration) if duration and duration > 0 else None
    tempo_report["scope"] = "decoded_initial_audio_only"
    peaks = librosa.onset.onset_detect(onset_envelope=onset_env, sr=sr, hop_length=HOP, units="time", backtrack=False)
    # Sequence entries represent detected onset times and normalized local onset strength.
    onset_frames = librosa.time_to_frames(peaks, sr=sr, hop_length=HOP)
    onset_sequence = []
    max_strength = float(np.max(onset_env)) if onset_env.size else 0.0
    for t, frame in zip(peaks, onset_frames):
        strength = float(onset_env[min(max(int(frame), 0), len(onset_env) - 1)]) if len(onset_env) else 0.0
        onset_sequence.append({"time": float(t), "strength": strength / max_strength if max_strength > 0 else 0.0})
    return {
        "duration_seconds": duration if duration is not None else float(len(y) / sr),
        "key_name": key_name,
        "key_confidence": key_confidence,
        "tempo_bpm": tempo_bpm,
        "time_signature": time_signature,
        "time_signature_confidence": meter_confidence,
        "meter_analysis": meter_report,
        "tempo_analysis": tempo_report,
        "beat_timestamps": beat_times,
        "onset_sequence": onset_sequence,
    }


def is_unchanged(conn: psycopg.Connection, path: str, size: int, mtime: float) -> bool:
    row = conn.execute(
        "SELECT file_size, file_mtime, time_signature, meter_analysis "
        "FROM audio_analysis WHERE file_path = %s",
        (path,),
    ).fetchone()
    if not row or row[0] != size or row[1] != mtime:
        return False
    report = row[3] or {}
    # Retry old nulls once with the current estimator, but do not decode a
    # track on every scan after the current estimator already found ambiguity.
    return bool(row[2] is not None or report.get("algorithm") == METER_ANALYSIS_VERSION)


def save_result(conn: psycopg.Connection, path: str, stat: os.stat_result, result: dict[str, Any]) -> None:
    with conn.transaction():
        conn.execute(
            """INSERT INTO audio_analysis
               (file_path, file_name, file_size, file_mtime, duration_seconds, key_name,
                key_confidence, tempo_bpm, beat_timestamps, onset_sequence, analyzed_at, tempo_analysis,
                time_signature, time_signature_confidence, meter_analysis)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (file_path) DO UPDATE SET
                 file_name = EXCLUDED.file_name, file_size = EXCLUDED.file_size,
                 file_mtime = EXCLUDED.file_mtime, duration_seconds = EXCLUDED.duration_seconds,
                 key_name = EXCLUDED.key_name, key_confidence = EXCLUDED.key_confidence,
                 tempo_bpm = EXCLUDED.tempo_bpm, beat_timestamps = EXCLUDED.beat_timestamps,
                 onset_sequence = EXCLUDED.onset_sequence, analyzed_at = EXCLUDED.analyzed_at,
                 tempo_analysis = EXCLUDED.tempo_analysis,
                 time_signature = EXCLUDED.time_signature,
                 time_signature_confidence = EXCLUDED.time_signature_confidence,
                 meter_analysis = EXCLUDED.meter_analysis""",
            (path, Path(path).name, stat.st_size, float(stat.st_mtime), result["duration_seconds"],
             result["key_name"], result["key_confidence"], result["tempo_bpm"],
             Jsonb(result["beat_timestamps"]), Jsonb(result["onset_sequence"]), datetime.now(timezone.utc),
             Jsonb(result["tempo_analysis"]), result["time_signature"], result["time_signature_confidence"],
             Jsonb(result["meter_analysis"])),
        )


def configure_logging(level_name: str, log_file: str, max_bytes: int, backup_count: int) -> None:
    level = getattr(logging, level_name.upper(), None)
    if not isinstance(level, int):
        raise ValueError(f"invalid log level: {level_name}")
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    logger = logging.getLogger()
    logger.setLevel(level)
    logger.handlers.clear()
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)
    if log_file:
        file_path = Path(log_file).expanduser()
        file_path.parent.mkdir(parents=True, exist_ok=True)
        rotating = RotatingFileHandler(file_path, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8")
        rotating.setFormatter(formatter)
        logger.addHandler(rotating)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recursively analyze audio and upsert estimates into PostgreSQL.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help=f"INI configuration file (default: {DEFAULT_CONFIG}).")
    parser.add_argument("--root", help="Audio root; overrides config and MUSIC_ROOT.")
    parser.add_argument("--force", action="store_true", help="Reanalyze files even when size and mtime are unchanged.")
    parser.add_argument("--analysis-seconds", type=float, default=None, help="Maximum initial audio duration analyzed.")
    args = parser.parse_args()

    config = configparser.ConfigParser()
    if not config.read(args.config, encoding="utf-8"):
        parser.error(f"configuration file not found or unreadable: {args.config}")
    scan = config["scan"] if config.has_section("scan") else {}
    database = config["postgresql"] if config.has_section("postgresql") else {}
    logs = config["logging"] if config.has_section("logging") else {}
    root_arg = args.root or os.environ.get("MUSIC_ROOT") or scan.get("root", "")
    database_url = os.environ.get("DATABASE_URL") or database.get("url", "")
    try:
        configure_logging(logs.get("level", "INFO"), logs.get("file", "analyzer.log"),
                          int(logs.get("max_bytes", "5242880")), int(logs.get("backup_count", "3")))
    except (ValueError, OSError) as exc:
        parser.error(f"invalid logging configuration: {exc}")
    analysis_seconds = args.analysis_seconds if args.analysis_seconds is not None else float(scan.get("analysis_seconds", "600"))
    if not root_arg:
        parser.error("set [scan] root in config.ini or provide --root")
    if not database_url:
        parser.error("set [postgresql] url in config.ini or DATABASE_URL")
    root = Path(root_arg).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"music root is not a directory: {root}")
    if analysis_seconds <= 0:
        parser.error("analysis-seconds must be positive")

    scanned = analyzed = skipped = failed = 0
    try:
        # SELECTs must not start an outer transaction: save_result() owns
        # one transaction per file and commits before reporting success.
        with psycopg.connect(database_url, autocommit=True) as conn:
            identity = conn.execute(
                "SELECT current_database(), current_user, current_schema(), "
                "inet_server_addr()::text, inet_server_port()"
            ).fetchone()
            LOG.info("database=%s user=%s schema=%s server=%s port=%s table=audio_analysis",
                     *identity)
            for path in root.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in SUPPORTED:
                    continue
                scanned += 1
                try:
                    stat = path.stat()
                    canonical_path = str(path.resolve())
                    if not args.force and is_unchanged(conn, canonical_path, stat.st_size, stat.st_mtime):
                        skipped += 1
                        LOG.info("skip unchanged: %s", canonical_path)
                        continue
                    result = analyze(path, analysis_seconds)
                    save_result(conn, canonical_path, stat, result)
                    analyzed += 1
                    LOG.info("saved and committed: %s", canonical_path)
                except Exception:
                    failed += 1
                    LOG.exception("failed file: %s", path)
    except KeyboardInterrupt:
        LOG.warning("interrupted; previously committed files are preserved; "
                    "scanned=%d saved=%d skipped=%d failed=%d",
                    scanned, analyzed, skipped, failed)
        return 130
    except Exception:
        LOG.exception("database connection or scan failed")
        return 2
    LOG.info("finished scanned=%d analyzed=%d skipped=%d failed=%d", scanned, analyzed, skipped, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
