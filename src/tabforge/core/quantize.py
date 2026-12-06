"""Snap detected notes onto the beat grid."""

from __future__ import annotations

import numpy as np

from .types import BeatGrid, NoteEvent, TabNote


def quantize(notes: list[NoteEvent], grid: BeatGrid, min_confidence: float = 0.0,
             max_polyphony: int | None = None) -> list[TabNote]:
    """Filter by confidence, snap onsets/offsets to ticks, and resolve collisions.

    * Notes below ``min_confidence`` are dropped.
    * Duplicate (start tick, pitch) pairs keep the most confident note.
    * A note of the same pitch still sounding when it is re-struck is cut short.
    * If ``max_polyphony`` is given, only the most confident notes per tick are kept.
    """
    kept = [n for n in notes if n.confidence >= min_confidence and n.end > n.start]
    if not kept:
        return []
    starts = np.round(grid.time_to_tick(np.array([n.start for n in kept]))).astype(int)
    ends = np.round(grid.time_to_tick(np.array([n.end for n in kept]))).astype(int)
    best: dict[tuple[int, int], TabNote] = {}
    for n, s, e in zip(kept, starts, ends):
        s = max(int(s), 0)
        tn = TabNote(id=0, start=s, duration=max(1, int(e) - s), pitch=n.pitch, confidence=n.confidence,
                     amplitude=n.amplitude, legato=n.legato, glide=n.glide)
        key = (s, n.pitch)
        if key not in best or best[key].confidence < tn.confidence:
            if key in best:
                tn.duration = max(tn.duration, best[key].duration)
            best[key] = tn
    out = sorted(best.values(), key=lambda t: (t.start, t.pitch))
    if max_polyphony:
        by_tick: dict[int, list[TabNote]] = {}
        for t in out:
            by_tick.setdefault(t.start, []).append(t)
        out = []
        for tick in sorted(by_tick):
            group = sorted(by_tick[tick], key=lambda t: -t.confidence)[:max_polyphony]
            out.extend(sorted(group, key=lambda t: t.pitch))
    last_by_pitch: dict[int, TabNote] = {}
    for t in out:
        prev = last_by_pitch.get(t.pitch)
        if prev is not None and prev.start + prev.duration > t.start:
            prev.duration = max(1, t.start - prev.start)
        last_by_pitch[t.pitch] = t
    for i, t in enumerate(out):
        t.id = i + 1
    return out
