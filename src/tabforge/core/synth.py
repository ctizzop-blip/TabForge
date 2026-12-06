"""Tiny additive "plucked string" synth for previewing detected notes by ear.

Timing uses the beat grid, so the preview lines up with the original audio
and with the playback cursor.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from .types import Tablature

PREVIEW_SR = 22050


def _pluck(freq: float, dur: float, sr: int, amp: float, bass: bool) -> np.ndarray:
    n = int((dur + 0.25) * sr)
    t = np.arange(n) / sr
    out = np.zeros(n, dtype=np.float64)
    n_harm = 4 if bass else 7
    base_decay = 1.6 if bass else 2.4
    for k in range(1, n_harm + 1):
        fk = freq * k
        if fk > sr / 2.2:
            break
        out += (1.0 / k ** 1.3) * np.exp(-t * base_decay * (1 + 0.6 * (k - 1))) * np.sin(2 * np.pi * fk * t)
    attack = min(n, int(0.004 * sr))
    out[:attack] *= np.linspace(0, 1, attack)
    rel_start = int(dur * sr)
    if rel_start < n:
        out[rel_start:] *= np.exp(-np.arange(n - rel_start) / (0.04 * sr))
    return (out * amp).astype(np.float32)


def render_preview(tab: Tablature, sr: int = PREVIEW_SR, total_seconds: float | None = None) -> np.ndarray:
    grid = tab.grid
    bass = tab.instrument.startswith("bass")
    if not tab.notes:
        return np.zeros(int(sr * (total_seconds or 1.0)), np.float32)
    starts = grid.tick_to_time(np.array([n.start for n in tab.notes], float))
    ends = grid.tick_to_time(np.array([n.start + max(1, n.duration) for n in tab.notes], float))
    length = max(float(ends.max()) + 0.5, total_seconds or 0.0)
    buf = np.zeros(int(length * sr) + sr, np.float32)
    for n, s, e in zip(tab.notes, starts, ends):
        s = max(0.0, float(s))
        dur = max(0.08, float(e) - s)
        freq = 440.0 * 2 ** ((n.pitch - 69) / 12)
        w = _pluck(freq, dur, sr, 0.25 + 0.5 * n.amplitude, bass)
        i = int(s * sr)
        j = min(len(buf), i + len(w))
        buf[i:j] += w[: j - i]
    peak = float(np.max(np.abs(buf))) or 1.0
    return (buf / peak * 0.8).astype(np.float32)


def write_preview(tab: Tablature, path: str | Path, total_seconds: float | None = None) -> Path:
    path = Path(path)
    sf.write(str(path), render_preview(tab, total_seconds=total_seconds), PREVIEW_SR, subtype="PCM_16")
    return path
