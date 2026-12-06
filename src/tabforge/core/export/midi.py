"""Standard MIDI File export (type 1, one track) using mido."""

from __future__ import annotations

from pathlib import Path

import mido

from ..tuning import INSTRUMENTS
from ..types import Tablature

PPQ = 480


def write_midi(tab: Tablature, path: str | Path) -> None:
    sub = tab.grid.subdivision
    mid = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tab.grid.bpm), time=0))
    meta.append(mido.MetaMessage("time_signature", numerator=tab.grid.beats_per_bar,
                                 denominator=tab.grid.beat_unit, time=0))
    meta.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(meta)
    tr = mido.MidiTrack()
    inst = INSTRUMENTS.get(tab.instrument)
    tr.append(mido.MetaMessage("track_name", name=tab.title or (inst.label if inst else "Track"), time=0))
    tr.append(mido.Message("program_change", program=inst.midi_program if inst else 25, channel=0, time=0))
    events: list[tuple[int, int, int, int]] = []  # (abs_tick, order, pitch, velocity)
    for n in tab.notes:
        on = n.start * PPQ // sub
        off = (n.start + max(1, n.duration)) * PPQ // sub
        vel = int(max(30, min(127, 40 + n.amplitude * 87)))
        events.append((on, 1, n.pitch, vel))
        events.append((off, 0, n.pitch, 0))  # note-offs first at equal times
    events.sort()
    now = 0
    for t, kind, pitch, vel in events:
        msg = "note_on" if kind == 1 else "note_off"
        tr.append(mido.Message(msg, note=pitch, velocity=vel, channel=0, time=t - now))
        now = t
    tr.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(tr)
    mid.save(str(path))
