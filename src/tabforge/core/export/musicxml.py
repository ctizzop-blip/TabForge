"""MusicXML 3.1 export: one part with a standard staff and a TAB staff (opens in MuseScore)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ... import APP_NAME, __version__
from ..tuning import FLAT_NAMES, INSTRUMENTS, SHARP_NAMES
from ..types import TabNote, Tablature
from .common import bar_slots, legato_origins, split_duration, ticks_to_64ths

TECH_TAG = {"h": "hammer-on", "p": "pull-off"}


def _pitch(el: ET.Element, midi: int, flats: bool) -> None:
    name = (FLAT_NAMES if flats else SHARP_NAMES)[midi % 12]
    p = ET.SubElement(el, "pitch")
    ET.SubElement(p, "step").text = name[0]
    if len(name) > 1:
        ET.SubElement(p, "alter").text = "-1" if name[1] == "b" else "1"
    ET.SubElement(p, "octave").text = str(midi // 12 - 1)


def write_musicxml(tab: Tablature, path: str | Path, *, techniques: bool = True) -> None:
    grid = tab.grid
    sub = grid.subdivision
    divisions = 16  # per quarter note: one division = one 64th note
    flats = tab.tuning.flats
    n_str = tab.tuning.n_strings
    inst = INSTRUMENTS.get(tab.instrument)
    is_bass = bool(inst and inst.is_bass)
    origins = legato_origins(tab) if techniques else {}
    starts_tech: dict[int, str] = {}  # origin note id -> technique it starts
    for dest_id, origin in origins.items():
        dest = tab.note_by_id(dest_id)
        if dest is not None:
            starts_tech[origin.id] = dest.technique

    root = ET.Element("score-partwise", version="3.1")
    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = tab.title or "TabForge transcription"
    ident = ET.SubElement(root, "identification")
    enc = ET.SubElement(ident, "encoding")
    ET.SubElement(enc, "software").text = f"{APP_NAME} {__version__}"
    plist = ET.SubElement(root, "part-list")
    sp = ET.SubElement(plist, "score-part", id="P1")
    ET.SubElement(sp, "part-name").text = inst.label if inst else "Guitar"
    mi = ET.SubElement(sp, "midi-instrument", id="P1-I1")
    ET.SubElement(mi, "midi-program").text = str((inst.midi_program if inst else 25) + 1)
    part = ET.SubElement(root, "part", id="P1")

    bars = bar_slots(tab)
    bar_divs = ticks_to_64ths(grid.ticks_per_bar, sub)
    for b, slots in enumerate(bars):
        m = ET.SubElement(part, "measure", number=str(b + 1))
        if b == 0:
            at = ET.SubElement(m, "attributes")
            ET.SubElement(at, "divisions").text = str(divisions)
            ET.SubElement(ET.SubElement(at, "key"), "fifths").text = "0"
            t = ET.SubElement(at, "time")
            ET.SubElement(t, "beats").text = str(grid.beats_per_bar)
            ET.SubElement(t, "beat-type").text = str(grid.beat_unit)
            ET.SubElement(at, "staves").text = "2"
            c1 = ET.SubElement(at, "clef", number="1")
            ET.SubElement(c1, "sign").text = "F" if is_bass else "G"
            ET.SubElement(c1, "line").text = "4" if is_bass else "2"
            ET.SubElement(c1, "clef-octave-change").text = "-1"
            c2 = ET.SubElement(at, "clef", number="2")
            ET.SubElement(c2, "sign").text = "TAB"
            ET.SubElement(c2, "line").text = "5"
            sd = ET.SubElement(at, "staff-details", number="2")
            ET.SubElement(sd, "staff-lines").text = str(n_str)
            for i, p in enumerate(tab.tuning.pitches):  # line 1 = lowest string
                st = ET.SubElement(sd, "staff-tuning", line=str(i + 1))
                name = (FLAT_NAMES if flats else SHARP_NAMES)[p % 12]
                ET.SubElement(st, "tuning-step").text = name[0]
                if len(name) > 1:
                    ET.SubElement(st, "tuning-alter").text = "-1" if name[1] == "b" else "1"
                ET.SubElement(st, "tuning-octave").text = str(p // 12 - 1)
            if tab.capo:
                ET.SubElement(sd, "capo").text = str(tab.capo)
            d = ET.SubElement(m, "direction", placement="above")
            mt = ET.SubElement(ET.SubElement(d, "direction-type"), "metronome")
            ET.SubElement(mt, "beat-unit").text = "quarter"
            ET.SubElement(mt, "per-minute").text = f"{grid.bpm:g}"
            ET.SubElement(d, "sound", tempo=f"{grid.bpm:g}")
        for staff, voice in ((1, 1), (2, 5)):
            if staff == 2:
                ET.SubElement(ET.SubElement(m, "backup"), "duration").text = str(bar_divs)
            for slot in slots:
                pieces = split_duration(ticks_to_64ths(slot.length, sub))
                for k, (u64, typ, dot, _) in enumerate(pieces):
                    dur = u64
                    if not slot.notes:
                        _rest(m, dur, typ, dot, voice, staff)
                        continue
                    tie_stop, tie_start = k > 0, k < len(pieces) - 1
                    for ci, n in enumerate(slot.notes):
                        _note(m, n, ci > 0, dur, typ, dot, voice, staff, flats, n_str, tie_start, tie_stop,
                              starts_tech.get(n.id) if k == len(pieces) - 1 else None,
                              n.technique if (techniques and k == 0 and n.id in origins) else None)
    tree = ET.ElementTree(root)
    ET.indent(tree)
    with open(path, "wb") as fh:
        fh.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        fh.write(b'<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
                 b'"http://www.musicxml.org/dtds/partwise.dtd">\n')
        tree.write(fh, encoding="utf-8", xml_declaration=False)


def _rest(m: ET.Element, dur: int, typ: str, dot: bool, voice: int, staff: int) -> None:
    n = ET.SubElement(m, "note")
    ET.SubElement(n, "rest")
    ET.SubElement(n, "duration").text = str(dur)
    ET.SubElement(n, "voice").text = str(voice)
    ET.SubElement(n, "type").text = typ
    if dot:
        ET.SubElement(n, "dot")
    ET.SubElement(n, "staff").text = str(staff)


def _note(m: ET.Element, tn: TabNote, chord: bool, dur: int, typ: str, dot: bool, voice: int, staff: int,
          flats: bool, n_str: int, tie_start: bool, tie_stop: bool, starts: str | None, ends: str | None) -> None:
    n = ET.SubElement(m, "note")
    if chord:
        ET.SubElement(n, "chord")
    _pitch(n, tn.pitch, flats)
    ET.SubElement(n, "duration").text = str(dur)
    if tie_stop:
        ET.SubElement(n, "tie", type="stop")
    if tie_start:
        ET.SubElement(n, "tie", type="start")
    ET.SubElement(n, "voice").text = str(voice)
    ET.SubElement(n, "type").text = typ
    if dot:
        ET.SubElement(n, "dot")
    ET.SubElement(n, "staff").text = str(staff)
    nots = ET.SubElement(n, "notations")
    if tie_stop:
        ET.SubElement(nots, "tied", type="stop")
    if tie_start:
        ET.SubElement(nots, "tied", type="start")
    for tech, kind in ((ends, "stop"), (starts, "start")):
        if tech in ("/", "\\"):
            ET.SubElement(nots, "slide", type=kind, number="1")
    tech_el = ET.SubElement(nots, "technical")
    for tech, kind in ((ends, "stop"), (starts, "start")):
        if tech in TECH_TAG:
            el = ET.SubElement(tech_el, TECH_TAG[tech], type=kind, number="1")
            if kind == "start":
                el.text = tech.upper()
    ET.SubElement(tech_el, "string").text = str(n_str - tn.string)
    ET.SubElement(tech_el, "fret").text = str(tn.fret)
