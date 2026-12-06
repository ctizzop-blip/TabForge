"""Rhythm helpers shared by the notation exporters (MusicXML, GP5)."""

from __future__ import annotations

from dataclasses import dataclass

from ..types import TabNote, Tablature

# (length in 64th notes, type name, dotted, gp denominator)
DURATIONS = [
    (64, "whole", False, 1), (48, "half", True, 2), (32, "half", False, 2),
    (24, "quarter", True, 4), (16, "quarter", False, 4), (12, "eighth", True, 8),
    (8, "eighth", False, 8), (6, "16th", True, 16), (4, "16th", False, 16),
    (3, "32nd", True, 32), (2, "32nd", False, 32), (1, "64th", False, 64),
]


def split_duration(units64: int) -> list[tuple[int, str, bool, int]]:
    """Greedy split of a length (in 64th notes) into notatable durations."""
    out = []
    while units64 > 0:
        for d in DURATIONS:
            if d[0] <= units64:
                out.append(d)
                units64 -= d[0]
                break
    return out


@dataclass
class Slot:
    start: int  # tick inside the bar
    length: int  # ticks
    notes: list[TabNote]  # empty = rest


def bar_slots(tab: Tablature) -> list[list[Slot]]:
    """One monophonic-rhythm voice per bar: chords are held until the next onset,
    the note end or the bar line, whichever comes first; gaps become rests."""
    tpb = tab.grid.ticks_per_bar
    by_tick: dict[int, list[TabNote]] = {}
    for n in tab.notes:
        if n.string >= 0:
            by_tick.setdefault(n.start, []).append(n)
    onsets = sorted(by_tick)
    bars: list[list[Slot]] = []
    for b in range(tab.n_bars):
        lo, hi = b * tpb, (b + 1) * tpb
        slots: list[Slot] = []
        cursor = lo
        bar_onsets = [t for t in onsets if lo <= t < hi]
        for i, t in enumerate(bar_onsets):
            if t > cursor:
                slots.append(Slot(cursor - lo, t - cursor, []))
            nxt = bar_onsets[i + 1] if i + 1 < len(bar_onsets) else hi
            end = min(nxt, hi, max(n.start + n.duration for n in by_tick[t]))
            end = max(end, t + 1)
            slots.append(Slot(t - lo, end - t, sorted(by_tick[t], key=lambda n: n.pitch)))
            cursor = end
        if cursor < hi:
            slots.append(Slot(cursor - lo, hi - cursor, []))
        bars.append(slots)
    return bars


def ticks_to_64ths(ticks: int, subdivision: int) -> int:
    return ticks * 16 // subdivision


def legato_origins(tab: Tablature) -> dict[int, TabNote]:
    """Map destination-note id -> origin note for notes carrying h/p/slide marks."""
    out: dict[int, TabNote] = {}
    last_on_string: dict[int, TabNote] = {}
    for n in tab.sorted_notes():
        if n.technique and n.string in last_on_string:
            out[n.id] = last_on_string[n.string]
        last_on_string[n.string] = n
    return out
