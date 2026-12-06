"""Guitar Pro 5 export with PyGuitarPro."""

from __future__ import annotations

from pathlib import Path

import guitarpro as gp

from ..tuning import INSTRUMENTS
from ..types import Tablature
from .common import bar_slots, legato_origins, split_duration, ticks_to_64ths


def write_gp5(tab: Tablature, path: str | Path, *, techniques: bool = True) -> None:
    grid = tab.grid
    if grid.beat_unit not in (1, 2, 4, 8, 16, 32):
        raise ValueError("Guitar Pro needs a power-of-two time signature denominator")
    inst = INSTRUMENTS.get(tab.instrument)
    song = gp.Song()
    song.title = tab.title or "TabForge transcription"
    song.tempo = int(round(grid.bpm))
    track = song.tracks[0]
    track.name = inst.label if inst else "Guitar"
    n_str = tab.tuning.n_strings
    track.strings = [gp.GuitarString(i + 1, p) for i, p in enumerate(reversed(tab.tuning.pitches))]
    track.offset = tab.capo
    track.fretCount = max(24, tab.max_fret)
    track.channel.instrument = inst.midi_program if inst else 25
    if inst and inst.is_bass:
        track.clefTranspose = 12

    origins = legato_origins(tab) if techniques else {}
    origin_effect: dict[int, str] = {}
    for dest_id, origin in origins.items():
        dest = tab.note_by_id(dest_id)
        if dest is not None:
            origin_effect[origin.id] = dest.technique

    bars = bar_slots(tab)
    # measure headers: the song starts with one header/measure already
    while len(song.measureHeaders) < len(bars):
        song.newMeasure()
    sub = grid.subdivision
    for b, (header, measure, slots) in enumerate(zip(song.measureHeaders, track.measures, bars)):
        header.number = b + 1
        header.timeSignature.numerator = grid.beats_per_bar
        header.timeSignature.denominator.value = grid.beat_unit
        voice = measure.voices[0]
        for slot in slots:
            pieces = split_duration(ticks_to_64ths(slot.length, sub))
            for k, (_, _, dot, denom) in enumerate(pieces):
                beat = gp.Beat(voice)
                beat.duration = gp.Duration(value=denom, isDotted=dot)
                if not slot.notes:
                    beat.status = gp.BeatStatus.rest
                else:
                    beat.status = gp.BeatStatus.normal
                    for tn in slot.notes:
                        note = gp.Note(beat)
                        note.string = n_str - tn.string  # GP: 1 = highest string
                        note.value = tn.fret
                        note.velocity = int(max(30, min(127, 40 + tn.amplitude * 87)))
                        note.type = gp.NoteType.tie if k > 0 else gp.NoteType.normal
                        if k == len(pieces) - 1 and tn.id in origin_effect:
                            eff = origin_effect[tn.id]
                            if eff in ("h", "p"):
                                note.effect.hammer = True
                            elif eff in ("/", "\\"):
                                note.effect.slides = [gp.SlideType.legatoSlideTo]
                        beat.notes.append(note)
                voice.beats.append(beat)
    gp.write(song, str(path), version=(5, 1, 0))
