"""Auditable multi-window tempo estimates; scores are NOT probabilities."""
from __future__ import annotations

import librosa
import numpy as np
from scipy.signal import correlate, find_peaks

VERSION = "multiwindow-acf-fft-v2-integer-output"
HOP = 256
MIN_BPM, MAX_BPM = 40.0, 240.0


def _peaks(values, bpms, method):
    indexes, _ = find_peaks(values)
    indexes = sorted(indexes, key=lambda i: values[i], reverse=True)[:5]
    scale = float(np.max(values)) if len(values) else 0.0
    return [{"bpm": float(bpms[i]), "strength": float(max(0, values[i]) / scale),
             "method": method} for i in indexes if scale > 0 and values[i] > 0]


def _integer_bpm(value):
    """Round BPM to the nearest integer (half values round upward)."""
    return int(np.floor(float(value) + 0.5))


def _round_report_bpms(value):
    """Round only BPM-valued report fields; heuristic scores retain precision."""
    if isinstance(value, dict):
        return {key: (_integer_bpm(item) if key == "bpm" and isinstance(item, (int, float))
                      else [_integer_bpm(v) for v in item] if key == "local_top_bpm" and isinstance(item, list)
                      else _round_report_bpms(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [_round_report_bpms(item) for item in value]
    return value


def estimate_tempo(y, sr):
    """Compare periodicity in non-overlapping windows, without octave folding.

    ACF and FFT share the same onset envelope: agreement is corroboration,
    not independent model validation. Beat tracking is not used to certify
    the BPM which was used to constrain that tracker.
    """
    hop = HOP
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop,
                                      aggregate=np.median)
    rate = sr / hop
    length = len(y) / sr
    windows = []
    for start in np.arange(0, length, 30.0):
        end = min(start + 30.0, length)
        if end - start < 12:
            continue
        z = env[int(start * rate):int(end * rate)].astype(float)
        if len(z) < 10 or np.max(z) < 1e-8 or np.std(z) < 1e-8:
            continue
        z = z - np.mean(z)
        ac = correlate(z, z, mode="full", method="fft")[len(z)-1:]
        ac /= np.arange(len(z), 0, -1)
        lo = max(1, int(np.floor(60 * rate / MAX_BPM)))
        hi = min(len(z)-1, int(np.ceil(60 * rate / MIN_BPM)))
        # Dense interpolation permits peak localization, not extra information.
        grid = np.linspace(MIN_BPM, MAX_BPM, 4001)
        ac_grid = np.interp(60 * rate / grid, np.arange(lo, hi+1), ac[lo:hi+1])
        ac_peaks = _peaks(ac_grid, grid, "autocorrelation")
        spectrum = np.abs(np.fft.rfft(z * np.hanning(len(z)), n=32768)) ** 2
        freq = np.fft.rfftfreq(32768, d=1 / rate) * 60
        fft_grid = np.interp(grid, freq, spectrum)
        fft_peaks = _peaks(fft_grid, grid, "onset_fft")
        candidates = []
        for p in ac_peaks:
            matching = [q for q in fft_peaks if abs(q["bpm"] / p["bpm"] - 1) <= .04]
            support = max((q["strength"] for q in matching), default=0.0)
            candidates.append({"bpm": p["bpm"],
                               "score": .65 * p["strength"] + .35 * support,
                               "acf_strength": p["strength"], "fft_support": support})
        candidates.sort(key=lambda p: p["score"], reverse=True)
        windows.append({"start_seconds": float(start), "end_seconds": float(end),
                        "candidates": candidates[:5], "fft_peaks": fft_peaks})
    usable = [w for w in windows if w["candidates"]]
    report = {"algorithm": VERSION, "librosa_version": librosa.__version__,
              "numpy_version": np.__version__, "sample_rate": sr, "hop_length": hop,
              "bpm_range": [MIN_BPM, MAX_BPM], "window_seconds": 30,
              "analyzed_seconds": length, "windows": windows,
              "score_type": "heuristic_not_calibrated_probability"}
    if not usable:
        report.update(status="insufficient_rhythm", alternatives=[], quality_score=0.0)
        return None, [], env, _round_report_bpms(report)
    # Choose the tempo family with strongest support across ALL windows.
    seeds = [p["bpm"] for w in usable for p in w["candidates"]]
    clusters = []
    for seed in seeds:
        matches = []
        for w in usable:
            options = [p for p in w["candidates"] if abs(p["bpm"] / seed - 1) <= .03]
            if options:
                matches.append(max(options, key=lambda p: p["score"]))
        score = sum(p["score"] for p in matches) / len(usable)
        bpm = float(np.average([p["bpm"] for p in matches], weights=[p["score"] for p in matches]))
        clusters.append({"bpm": bpm, "score": score, "window_support": len(matches)/len(usable)})
    clusters.sort(key=lambda p: p["score"], reverse=True)
    distinct = []
    for p in clusters:
        if all(abs(p["bpm"] / q["bpm"] - 1) > .04 for q in distinct):
            distinct.append(p)
    best = distinct[0]
    alternatives = distinct[1:6]
    octave = [p for p in alternatives if min(abs(p["bpm"]/best["bpm"]-2),
                                             abs(p["bpm"]/best["bpm"]-.5)) < .06
              and p["score"] >= .8 * best["score"]]
    local = np.array([w["candidates"][0]["bpm"] for w in usable])
    agreement = float(np.mean(np.abs(local / best["bpm"] - 1) <= .04))
    margin = max(0.0, 1 - alternatives[0]["score"] / best["score"]) if alternatives else 1.0
    quality = agreement * min(1.0, len(usable)/3) * (.5 + .5 * margin)
    status = "review_required"
    if octave:
        status = "half_double_ambiguous"
    elif len(usable) >= 3 and agreement >= .8 and margin >= .15:
        status = "consistent_estimate"
    # Keep full precision for beat tracking, but expose and persist whole BPMs.
    report.update(status=status, quality_score=quality, window_agreement=agreement,
                  candidate_margin=margin, alternatives=alternatives,
                  selected_candidate=best, needs_review=status != "consistent_estimate",
                  local_top_bpm=local.tolist())
    # Beat positions follow the selected tempo; NOT an independent accuracy test.
    _, frames = librosa.beat.beat_track(onset_envelope=env, sr=sr, hop_length=hop,
                                       bpm=best["bpm"], units="frames")
    beats = librosa.frames_to_time(frames, sr=sr, hop_length=hop).astype(float).tolist()
    report = _round_report_bpms(report)
    return _integer_bpm(best["bpm"]), beats, env, report
