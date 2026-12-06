"""String/fret assignment by dynamic programming (Viterbi) over all playable shapes.

Notes that start on the same tick form an *event* (a single note or a chord).
For each event every playable assignment is enumerated: each note on a
different string, frets within range, and fretted notes spanning no more than
``MAX_STRETCH`` frets. Each assignment is a Viterbi state with a local cost
(high frets, stretches, skipped strings), and moving between states costs a
hand-position jump that is discounted when there is time (a rest) to move.
The cheapest path through all events is chosen.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np

from .types import TabNote
from .tuning import Tuning

MAX_STRETCH = 4  # max fret distance between fretted notes in one shape
MAX_STATES = 64


@dataclass(frozen=True)
class FretCosts:
    high_fret_start: int = 15  # frets above this are penalised
    high_fret: float = 2.5  # per fret above high_fret_start
    fret_height: float = 0.04  # mild preference for lower positions
    open_string: float = -0.1  # tiny bonus for open strings
    stretch: float = 1.2  # per fret of span beyond 2
    string_skip: float = 0.4  # per unused string inside a chord
    jump_small: float = 0.35  # per fret for shifts up to 2 frets
    jump_large: float = 1.0  # per fret for bigger shifts
    shift_penalty: float = 1.5  # fixed cost of any shift > 2 frets
    rest_discount: float = 1.0  # jump cost divided by (1 + rest_beats * rest_discount)
    same_string_bonus: float = -0.15  # consecutive single notes on one string (legato friendly)


@dataclass
class _State:
    assign: tuple[tuple[int, int], ...]  # (string, fret) per note in the event, in event order
    local: float
    pos: float | None  # hand position (lowest fretted fret) or None if all open


def positions_for_pitch(pitch: int, tuning: Tuning, capo: int, max_fret: int) -> list[tuple[int, int]]:
    """All (string, fret) pairs producing ``pitch``; frets are counted from the capo."""
    out = []
    for s, open_pitch in enumerate(tuning.pitches):
        f = pitch - (open_pitch + capo)
        if 0 <= f <= max_fret - capo:
            out.append((s, f))
    return out


def _local_cost(assign: tuple[tuple[int, int], ...], c: FretCosts) -> float:
    frets = [f for _, f in assign]
    fretted = [f for f in frets if f > 0]
    cost = 0.0
    for f in frets:
        if f == 0:
            cost += c.open_string
        else:
            cost += c.fret_height * f + c.high_fret * max(0, f - c.high_fret_start)
    if len(fretted) >= 2:
        span = max(fretted) - min(fretted)
        cost += c.stretch * max(0, span - 2)
    if len(assign) >= 2:
        strings = sorted(s for s, _ in assign)
        cost += c.string_skip * ((strings[-1] - strings[0] + 1) - len(strings))
    return cost


def _is_playable(assign: tuple[tuple[int, int], ...]) -> bool:
    strings = [s for s, _ in assign]
    if len(set(strings)) != len(strings):
        return False
    fretted = [f for _, f in assign if f > 0]
    return not fretted or max(fretted) - min(fretted) <= MAX_STRETCH


def event_states(pitches: list[int], tuning: Tuning, capo: int, max_fret: int,
                 c: FretCosts, fixed: dict[int, tuple[int, int]] | None = None) -> list[_State]:
    """Enumerate playable shapes for one event (``fixed`` pins note index -> (string, fret))."""
    options = []
    for i, p in enumerate(pitches):
        if fixed and i in fixed:
            options.append([fixed[i]])
        else:
            options.append(positions_for_pitch(p, tuning, capo, max_fret))
    states: list[_State] = []
    for combo in itertools.product(*options):
        if _is_playable(combo):
            fretted = [f for _, f in combo if f > 0]
            states.append(_State(combo, _local_cost(combo, c), float(min(fretted)) if fretted else None))
    states.sort(key=lambda s: s.local)
    return states[:MAX_STATES]


def _transition(prev_pos: np.ndarray, cur_pos: np.ndarray, rest_beats: float, c: FretCosts) -> np.ndarray:
    """Cost matrix [prev, cur]; NaN positions (all-open shapes) cost nothing to reach."""
    d = np.abs(prev_pos[:, None] - cur_pos[None, :])
    cost = np.where(d <= 2, d * c.jump_small, c.shift_penalty + d * c.jump_large)
    cost = cost / (1.0 + max(rest_beats, 0.0) * c.rest_discount)
    return np.nan_to_num(cost, nan=0.0)


def assign_frets(notes: list[TabNote], tuning: Tuning, capo: int = 0, max_fret: int = 24,
                 costs: FretCosts | None = None, subdivision: int = 4) -> tuple[list[TabNote], int]:
    """Assign string/fret to every note in place. Returns (placed_notes, n_dropped).

    Notes outside the instrument's range, or that cannot fit in a playable chord
    shape even after dropping the least confident notes, are dropped.
    Notes with ``edited=True`` keep their string/fret (user corrections).
    """
    c = costs or FretCosts()
    n_strings = tuning.n_strings
    events: dict[int, list[TabNote]] = {}
    for n in notes:
        events.setdefault(n.start, []).append(n)
    ticks = sorted(events)
    dropped = 0
    ev_notes: list[list[TabNote]] = []
    ev_states: list[list[_State]] = []
    for t in ticks:
        group = sorted(events[t], key=lambda n: -n.confidence)
        # remove notes with no position on the neck at all
        playable = []
        for n in group:
            if n.edited and 0 <= n.string < n_strings:
                playable.append(n)
            elif positions_for_pitch(n.pitch, tuning, capo, max_fret):
                playable.append(n)
            else:
                dropped += 1
        group = playable[:n_strings]
        dropped += len(playable) - len(group)
        while group:
            fixed = {i: (n.string, n.fret) for i, n in enumerate(group) if n.edited and n.string >= 0}
            states = event_states([n.pitch for n in group], tuning, capo, max_fret, c, fixed)
            if states:
                break
            # drop the least confident unedited note and retry
            idx = max((i for i, n in enumerate(group) if not n.edited), default=None,
                      key=lambda i: (-group[i].confidence, i))
            if idx is None:
                states = [_State(tuple(fixed[i] for i in range(len(group))), 0.0, None)]
                break
            group.pop(idx)
            dropped += 1
        if group:
            ev_notes.append(group)
            ev_states.append(states)
    if not ev_notes:
        return [], dropped

    # Viterbi forward pass
    total = np.array([s.local for s in ev_states[0]])
    pos = np.array([np.nan if s.pos is None else s.pos for s in ev_states[0]])
    eff_pos = pos.copy()  # position carried through open-string shapes
    single_string = [s.assign[0][0] if len(s.assign) == 1 else -1 for s in ev_states[0]]
    back: list[np.ndarray] = []
    for k in range(1, len(ev_notes)):
        states = ev_states[k]
        prev_end = max(n.start + n.duration for n in ev_notes[k - 1])
        rest_beats = max(0, ev_notes[k][0].start - prev_end) / subdivision
        cur_pos = np.array([np.nan if s.pos is None else s.pos for s in states])
        trans = _transition(eff_pos, cur_pos, rest_beats, c)
        cur_single = [s.assign[0][0] if len(s.assign) == 1 else -1 for s in states]
        if c.same_string_bonus:
            same = np.array([[1.0 if a >= 0 and a == b else 0.0 for b in cur_single] for a in single_string])
            trans = trans + same * c.same_string_bonus
        cand = total[:, None] + trans
        arg = np.argmin(cand, axis=0)
        total = cand[arg, np.arange(len(states))] + np.array([s.local for s in states])
        eff_pos = np.where(np.isnan(cur_pos), eff_pos[arg], cur_pos)
        single_string = cur_single
        back.append(arg)

    # backtrack
    idx = int(np.argmin(total))
    choice = [idx]
    for arg in reversed(back):
        idx = int(arg[idx])
        choice.append(idx)
    choice.reverse()
    placed: list[TabNote] = []
    for group, states, ci in zip(ev_notes, ev_states, choice):
        for n, (s, f) in zip(group, states[ci].assign):
            n.string, n.fret = s, f
            placed.append(n)
    placed.sort(key=lambda n: (n.start, n.string))
    return placed, dropped


def check_shape(assign: list[tuple[int, int]]) -> bool:
    """Public helper (used by the editor): is this set of (string, fret) playable?"""
    return _is_playable(tuple(assign))
