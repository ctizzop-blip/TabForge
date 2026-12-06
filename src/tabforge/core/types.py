"""Plain data classes shared by every stage of the engine."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .tuning import Tuning


@dataclass
class NoteEvent:
    """A detected note in seconds (output of transcription)."""

    start: float
    end: float
    pitch: int  # MIDI
    confidence: float  # 0..1
    amplitude: float = 0.5  # relative loudness 0..1
    legato: bool = False  # starts with no new pluck (continuous pitch from previous note)
    glide: bool = False  # pitch slid into this note


@dataclass
class TabNote:
    """A quantized, fretted note. Ticks are grid subdivisions (default 1/16 notes)."""

    id: int
    start: int
    duration: int
    pitch: int
    confidence: float
    string: int = -1  # 0 = lowest string
    fret: int = -1  # relative to capo
    amplitude: float = 0.5
    legato: bool = False
    glide: bool = False
    technique: str = ""  # "", "h", "p", "/", "\\"
    edited: bool = False  # changed by the user


@dataclass
class BeatGrid:
    """Mapping between seconds and grid ticks.

    ``beat_times`` are the times of quarter-note beats (may be tracked, i.e.
    tempo-varying). Ticks are ``subdivision`` per beat, and tick 0 is the
    start of bar 1 (``origin_beat`` is the beat index of that downbeat; it may
    be negative when there is a pickup before the first tracked beat).
    """

    beat_times: np.ndarray
    bpm: float
    subdivision: int = 4
    beats_per_bar: int = 4
    beat_unit: int = 4
    origin_beat: int = 0

    @property
    def ticks_per_bar(self) -> int:
        # a bar of N beat_unit notes, expressed in quarter-note-based ticks
        return int(round(self.beats_per_bar * self.subdivision * 4 / self.beat_unit))

    def _period(self) -> float:
        return 60.0 / self.bpm

    def time_to_beat(self, t: np.ndarray | float) -> np.ndarray:
        bt = self.beat_times
        t = np.asarray(t, dtype=float)
        if len(bt) < 2:
            t0 = bt[0] if len(bt) else 0.0
            return (t - t0) / self._period()
        idx = np.arange(len(bt), dtype=float)
        inner = np.interp(t, bt, idx)
        p0 = bt[1] - bt[0]
        p1 = bt[-1] - bt[-2]
        before = (t - bt[0]) / p0
        after = (len(bt) - 1) + (t - bt[-1]) / p1
        return np.where(t < bt[0], before, np.where(t > bt[-1], after, inner))

    def beat_to_time(self, b: np.ndarray | float) -> np.ndarray:
        bt = self.beat_times
        b = np.asarray(b, dtype=float)
        if len(bt) < 2:
            t0 = bt[0] if len(bt) else 0.0
            return t0 + b * self._period()
        idx = np.arange(len(bt), dtype=float)
        p0 = bt[1] - bt[0]
        p1 = bt[-1] - bt[-2]
        inner = np.interp(b, idx, bt)
        return np.where(b < 0, bt[0] + b * p0, np.where(b > len(bt) - 1, bt[-1] + (b - (len(bt) - 1)) * p1, inner))

    def time_to_tick(self, t):
        return (self.time_to_beat(t) - self.origin_beat) * self.subdivision

    def tick_to_time(self, tick):
        return self.beat_to_time(np.asarray(tick, dtype=float) / self.subdivision + self.origin_beat)


@dataclass
class Tablature:
    tuning: Tuning
    capo: int
    grid: BeatGrid
    notes: list[TabNote]
    instrument: str = "guitar"
    title: str = ""
    max_fret: int = 24
    dropped: int = 0  # notes that could not be placed on the instrument

    @property
    def n_bars(self) -> int:
        if not self.notes:
            return 1
        end = max(n.start + max(n.duration, 1) for n in self.notes)
        return max(1, -(-end // self.grid.ticks_per_bar))

    def note_by_id(self, note_id: int) -> TabNote | None:
        return next((n for n in self.notes if n.id == note_id), None)

    def sorted_notes(self) -> list[TabNote]:
        return sorted(self.notes, key=lambda n: (n.start, n.string))


@dataclass
class RawAnalysis:
    """Cached result of the expensive stage (load/separate/transcribe/beats)."""

    source_path: str
    duration: float
    notes: list[NoteEvent]
    beat_times: np.ndarray
    bpm: float
    instrument: str
    method: str
    separated: bool
    stem_path: str | None = None  # temp WAV of the analysed (separated) audio
    mix_path: str | None = None  # temp WAV of the decoded full mix (for playback)
    warnings: list[str] = field(default_factory=list)
