"""Tempo and beat tracking, and construction of the beat grid used for quantization."""

from __future__ import annotations

import logging
import math

import numpy as np

from .types import BeatGrid, NoteEvent

log = logging.getLogger(__name__)

DEFAULT_BPM = 120.0


def detect_beats(y: np.ndarray, sr: int) -> tuple[float, np.ndarray]:
    """Return (bpm, beat_times_seconds) using librosa's dynamic-programming tracker."""
    import librosa

    if len(y) < sr:  # under a second: no meaningful tempo
        return DEFAULT_BPM, np.array([0.0])
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, hop_length=512, units="time", trim=True)
    beats = np.asarray(beats, dtype=float)
    tempo = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else 0.0
    if len(beats) >= 4:
        med = float(np.median(np.diff(beats)))
        bpm = 60.0 / med if med > 0 else tempo
    else:
        bpm = tempo
    if not bpm or not math.isfinite(bpm) or bpm <= 0:
        return DEFAULT_BPM, np.array([0.0])
    # keep the tempo in a readable range (halve / double)
    while bpm > 200:
        bpm /= 2
    while bpm < 50:
        bpm *= 2
    if len(beats) < 4:
        beats = np.array([beats[0] if len(beats) else 0.0])
    return round(bpm, 1), beats


def make_grid(notes: list[NoteEvent], beat_times: np.ndarray, detected_bpm: float, *,
              bpm_override: float | None = None, time_sig: tuple[int, int] = (4, 4),
              subdivision: int = 4) -> BeatGrid:
    """Build the grid. With a BPM override the grid is uniform, phase-locked to the
    first tracked beat. Tick 0 is placed at the start of the bar holding the first note."""
    beats_per_bar, beat_unit = time_sig
    if bpm_override:
        anchor = float(beat_times[0]) if len(beat_times) else (notes[0].start if notes else 0.0)
        period = 60.0 / bpm_override
        bt = np.array([anchor, anchor + period])
        bpm = float(bpm_override)
    else:
        bt = np.asarray(beat_times, dtype=float) if len(beat_times) else np.array([0.0])
        bpm = float(detected_bpm or DEFAULT_BPM)
        if len(bt) >= 2:
            # use the tracked beats only if they are reasonably regular
            d = np.diff(bt)
            if np.any(d <= 0):
                bt = np.array([bt[0], bt[0] + 60.0 / bpm])
    grid = BeatGrid(bt, bpm, subdivision, beats_per_bar, beat_unit, 0)
    bar_q = beats_per_bar * 4 / beat_unit  # bar length in quarter beats
    first = min((n.start for n in notes), default=float(bt[0]))
    # tiny epsilon so a note landing just before a bar line still belongs to it after rounding
    b0 = float(grid.time_to_beat(first)) + 0.5 / subdivision
    grid.origin_beat = math.floor(b0 / bar_q) * bar_q
    return grid
