"""Conservative detection of hammer-ons (h), pull-offs (p) and slides (/ \\).

A mark is only placed when *all* of these hold:
* the note was detected as legato (no new pluck) by the transcriber;
* both it and the previous note are single notes (not part of chords);
* both are on the same string and the previous note sounds right up to it;
* both notes are reasonably confident.
Slides additionally need an audible glide through the pitches in between.
"""

from __future__ import annotations

from .types import TabNote

MIN_CONF = 0.45
MAX_LEGATO_FRETS = 5


def detect_techniques(notes: list[TabNote], enabled: bool = True) -> None:
    for n in notes:
        if not n.edited:
            n.technique = ""
    if not enabled:
        return
    by_tick: dict[int, list[TabNote]] = {}
    for n in notes:
        by_tick.setdefault(n.start, []).append(n)
    ticks = sorted(by_tick)
    for a_t, b_t in zip(ticks, ticks[1:]):
        if len(by_tick[a_t]) != 1 or len(by_tick[b_t]) != 1:
            continue
        a, b = by_tick[a_t][0], by_tick[b_t][0]
        if b.edited or not b.legato or a.string != b.string or a.string < 0:
            continue
        if min(a.confidence, b.confidence) < MIN_CONF:
            continue
        if a.start + a.duration < b.start:  # gap: re-plucked
            continue
        diff = b.fret - a.fret
        if diff == 0:
            continue
        if b.glide and a.fret > 0 and b.fret > 0:
            b.technique = "/" if diff > 0 else "\\"
        elif abs(diff) <= MAX_LEGATO_FRETS and not b.glide:
            b.technique = "h" if diff > 0 else "p"
