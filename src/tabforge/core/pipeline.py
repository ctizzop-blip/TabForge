"""The analysis pipeline.

Stage A, ``analyze()`` (slow, cached by the caller):
    load -> (optional) separate stem -> detect notes -> track beats
Stage B, ``build_tab()`` (fast, re-run when settings change):
    confidence filter -> quantize to beat grid -> assign string/fret ->
    technique marks
Rendering and export work on the resulting :class:`Tablature`.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from ..paths import get_paths
from . import audio as audio_mod
from .errors import CancelledError, TabForgeError
from .fretting import assign_frets
from .quantize import quantize
from .techniques import detect_techniques
from .tempo import detect_beats, make_grid
from .tuning import INSTRUMENTS, Tuning, default_tuning
from .types import RawAnalysis, Tablature, TabNote

log = logging.getLogger(__name__)

ProgressFn = Callable[[float, str], None]


class CancelToken:
    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    def is_set(self) -> bool:
        return self._ev.is_set()

    __call__ = is_set


@dataclass
class AnalysisOptions:
    instrument: str = "guitar"  # guitar | bass | bass5
    separate: bool = True
    bass_method: str = "pyin"  # pyin | basic-pitch (bass only)
    device: str = "auto"  # auto | cpu | cuda
    tuning: Tuning | None = None  # used to set the detection frequency range


@dataclass
class TabOptions:
    tuning: Tuning
    capo: int = 0
    min_confidence: float = 0.3
    bpm: float | None = None  # override; None = detected
    time_sig: tuple[int, int] = (4, 4)
    subdivision: int = 4  # grid ticks per quarter note (4 = 16ths, 2 = 8ths)
    techniques: bool = True
    # user corrections keyed by (start_tick, original_pitch): (string, fret) or None to delete
    overrides: dict[tuple[int, int], tuple[int, int] | None] = field(default_factory=dict)


_job_counter = 0


def _workdir() -> Path:
    global _job_counter
    _job_counter += 1
    d = get_paths().temp_dir() / f"job{_job_counter}-{int(time.time())}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def analyze(path: str | Path, opts: AnalysisOptions, progress: ProgressFn | None = None,
            cancel: Callable[[], bool] | None = None) -> RawAnalysis:
    """Run the expensive part of the pipeline. Raises CancelledError / TabForgeError."""
    def report(frac: float, msg: str) -> None:
        if cancel and cancel():
            raise CancelledError()
        if progress:
            progress(max(0.0, min(1.0, frac)), msg)

    inst = INSTRUMENTS.get(opts.instrument)
    if inst is None:
        raise TabForgeError(f"Unknown instrument '{opts.instrument}'")
    tuning = opts.tuning or default_tuning(opts.instrument)
    t0 = time.time()
    work = _workdir()
    warnings: list[str] = []

    report(0.0, "Loading audio…")
    info = audio_mod.prepare_audio(path, work, cancel)
    log.info("Loaded %s: %.1f s, %d ch", info.source.name, info.duration, info.channels)
    if info.duration > 15 * 60:
        warnings.append("Long file: analysis may take a while.")

    sep_span = (0.05, 0.55) if opts.separate else (0.05, 0.05)
    stem_path = info.wav_path
    separated = False
    if opts.separate:
        from . import separation

        report(0.05, "Separating instrument from the mix (Demucs)…")
        stem_path = separation.separate_stem(
            info, opts.instrument, work,
            progress=lambda f: report(sep_span[0] + f * (sep_span[1] - sep_span[0]),
                                      f"Separating instrument from the mix… {int(f * 100)}%"),
            cancel=cancel, device=opts.device)
        separated = True

    report(sep_span[1], "Preparing audio for pitch detection…")
    method = "pyin" if inst.is_bass and opts.bass_method == "pyin" else "basic-pitch"
    lo_hz = 440.0 * 2 ** ((min(tuning.pitches) - 2 - 69) / 12)
    hi_hz = 440.0 * 2 ** ((max(tuning.pitches) + inst.max_fret + 1 - 69) / 12)
    tr_lo, tr_hi = sep_span[1] + 0.02, 0.92
    from . import transcribe

    if method == "pyin":
        y = audio_mod.read_mono(stem_path, 22050)
        notes = transcribe.pyin_notes(
            y, 22050, fmin=max(25.0, lo_hz), fmax=min(hi_hz, 1000.0),
            progress=lambda f: report(tr_lo + f * (tr_hi - tr_lo), f"Detecting notes (pYIN)… {int(f * 100)}%"),
            cancel=cancel)
    else:
        y = audio_mod.read_mono(stem_path, transcribe.BP_SR)
        notes = transcribe.basic_pitch_notes(
            y, fmin=max(25.0, lo_hz * 0.97), fmax=hi_hz,
            progress=lambda f: report(tr_lo + f * (tr_hi - tr_lo),
                                      f"Detecting notes (basic-pitch)… {int(f * 100)}%"),
            cancel=cancel)
    log.info("Detected %d notes with %s", len(notes), method)

    report(0.93, "Tracking tempo and beats…")
    # Beat tracking works better on the full mix than on a separated stem.
    mix = audio_mod.read_mono(info.wav_path, 22050)
    bpm, beats = detect_beats(mix, 22050)
    del mix
    if not notes:
        warnings.append("No notes were detected. Try lowering the confidence filter, or toggling "
                        "source separation.")
    report(1.0, f"Analysis done in {time.time() - t0:.0f} s")
    return RawAnalysis(source_path=str(info.source), duration=info.duration, notes=notes, beat_times=beats,
                       bpm=bpm, instrument=opts.instrument, method=method, separated=separated,
                       stem_path=str(stem_path), mix_path=str(info.wav_path), warnings=warnings)


def build_tab(raw: RawAnalysis, opts: TabOptions, title: str = "") -> Tablature:
    """Turn cached analysis into a fretted tablature (fast; safe to call on every UI change)."""
    inst = INSTRUMENTS[raw.instrument]
    grid = make_grid(raw.notes, raw.beat_times, raw.bpm, bpm_override=opts.bpm, time_sig=opts.time_sig,
                     subdivision=opts.subdivision)
    notes = quantize(raw.notes, grid, opts.min_confidence, max_polyphony=opts.tuning.n_strings)
    notes = _apply_overrides(notes, opts)
    placed, dropped = assign_frets(notes, opts.tuning, opts.capo, inst.max_fret, subdivision=opts.subdivision)
    detect_techniques(placed, opts.techniques)
    return Tablature(opts.tuning, opts.capo, grid, placed, raw.instrument,
                     title or Path(raw.source_path).stem, inst.max_fret, dropped)


def _apply_overrides(notes: list[TabNote], opts: TabOptions) -> list[TabNote]:
    if not opts.overrides:
        return notes
    out = []
    for n in notes:
        key = (n.start, n.pitch)
        if key in opts.overrides:
            ov = opts.overrides[key]
            if ov is None:
                continue
            s, f = ov
            n.string, n.fret, n.edited = s, f, True
            n.pitch = opts.tuning.pitches[s] + opts.capo + f
        out.append(n)
    return out


def tab_from_events(raw_notes, beat_times: np.ndarray | None, bpm: float, opts: TabOptions,
                    instrument: str = "guitar") -> Tablature:
    """Convenience for tests: build a tab straight from NoteEvents."""
    raw = RawAnalysis("synthetic", 0.0, list(raw_notes),
                      beat_times if beat_times is not None else np.array([0.0]), bpm, instrument, "test", False)
    return build_tab(raw, opts, title="synthetic")
