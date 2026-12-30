"""Conservative beat-synchronous time-signature estimation."""
from __future__ import annotations

import numpy as np
from tempo_analysis import HOP

VERSION = "beat-subdivision-accent-template-v2"

# Accent templates are expressed on eighth-note subdivisions. Half-beat
# sampling helps distinguish simple triple (3/4) from compound duple (6/8).
TEMPLATES = {
    "2/4": [1.0, -0.45, 0.15, -0.45],
    "3/4": [1.0, -0.45, 0.2, -0.45, 0.1, -0.45],
    "4/4": [1.0, -0.45, 0.15, -0.45, 0.55, -0.45, 0.15, -0.45],
    "5/4": [1.0, -0.45, 0.15, -0.45, 0.45, -0.45, 0.15, -0.45, 0.1, -0.45],
    "6/8": [1.0, -0.35, -0.35, 0.45, -0.35, -0.35],
    "7/8": [1.0, -0.4, 0.35, -0.4, 0.75, -0.4, 0.2],
    "9/8": [1.0, -0.35, -0.35, 0.35, -0.35, -0.35, 0.35, -0.35, -0.35],
    "12/8": [1.0, -0.35, -0.35, 0.35, -0.35, -0.35, 0.6, -0.35, -0.35, 0.35, -0.35, -0.35],
}


def _no_estimate(status, count=0):
    return None, None, {"algorithm": VERSION, "status": status, "candidates": [], "beat_count": count}


def estimate_time_signature(beats, onset_env, sr):
    """Score common meters from recurring accents on eighth-note positions.

    This uses two half-beat samples per tracked beat, local accent pooling,
    phase search (clips may begin mid-bar), and a conservative winner margin.
    It cannot always resolve meter from audio alone; uncertain cases stay null.
    """
    times = np.asarray(beats, dtype=float)
    env = np.asarray(onset_env, dtype=float)
    if len(times) < 16 or len(env) < 2 or not np.all(np.isfinite(times)):
        return _no_estimate("insufficient_beats", len(times))
    intervals = np.diff(times)
    valid = intervals[(intervals > 0.2) & (intervals < 2.0)]
    if len(valid) < 14:
        return _no_estimate("irregular_or_insufficient_beats", len(times))

    # Insert subdivisions at each local interval midpoint so tempo drift does
    # not accumulate against a grid extrapolated from one median beat length.
    grid_times = np.sort(np.concatenate((times, (times[:-1] + times[1:]) / 2.0)))
    # Remove duplicate/near-duplicate samples caused by invalid beat gaps.
    grid_times = grid_times[np.r_[True, np.diff(grid_times) > 0.03]]
    frame_rate = sr / HOP
    radius = max(1, int(round(0.03 * frame_rate)))
    accent = np.zeros(len(grid_times), dtype=float)
    for i, time in enumerate(grid_times):
        center = int(round(time * frame_rate))
        lo, hi = max(0, center - radius), min(len(env), center + radius + 1)
        if hi > lo:
            accent[i] = float(np.max(env[lo:hi]))
    if not np.all(np.isfinite(accent)) or float(np.std(accent)) < 1e-8:
        return _no_estimate("insufficient_accent_variation", len(times))

    # Compress dynamic range so one loud transient cannot dominate all bars.
    accent = np.log1p(np.maximum(accent, 0.0))
    accent = (accent - np.mean(accent)) / (np.std(accent) + 1e-12)
    scored = []
    for name, raw in TEMPLATES.items():
        template = np.asarray(raw, dtype=float)
        template = (template - template.mean()) / (template.std() + 1e-12)
        phase_scores = []
        best_bar_count = 0
        for phase in range(len(template)):
            aligned = accent[phase:]
            complete = len(aligned) // len(template)
            if complete < 3:
                continue
            observed = aligned[:complete * len(template)].reshape(complete, len(template)).mean(axis=0)
            expected = template
            if np.std(observed) > 1e-8:
                score = float(np.corrcoef(observed, expected)[0, 1])
                if np.isfinite(score):
                    phase_scores.append(score)
                    best_bar_count = max(best_bar_count, complete)
        finite = [v for v in phase_scores if np.isfinite(v)]
        score = max(0.0, max(finite)) if finite else 0.0
        scored.append({"signature": name, "score": score, "complete_bars": best_bar_count})

    scored.sort(key=lambda item: item["score"], reverse=True)
    best, second = scored[:2]
    margin = max(0.0, best["score"] - second["score"])
    # Require several complete bars and separation from competing meters.
    bars = best["complete_bars"]
    selected = best["signature"] if bars >= 3 and best["score"] >= 0.2 and margin >= 0.08 else None
    report = {"algorithm": VERSION, "status": "estimated" if selected else "ambiguous",
              "candidates": scored, "beat_count": int(len(times)),
              "approximate_bars": float(bars), "score_margin": float(margin),
              "score_type": "heuristic_correlation_not_probability"}
    return selected, float(margin) if selected else None, report
