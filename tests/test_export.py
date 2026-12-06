import xml.etree.ElementTree as ET

import mido
import numpy as np
import pytest

from tabforge.core.export import export
from tabforge.core.export.common import bar_slots, split_duration
from tabforge.core.synth import render_preview
from tabforge.core.tuning import get_tuning
from tabforge.core.types import BeatGrid, TabNote, Tablature

STD = get_tuning("guitar", "Standard E")


@pytest.fixture
def tab():
    g = BeatGrid(np.array([0.0, 0.5]), 120.0, 4, 4, 4, 0)
    notes = [
        TabNote(1, 0, 4, 40, 0.9, 0, 0),  # E2 open, quarter
        TabNote(2, 4, 2, 57, 0.9, 2, 7),  # A3 D-string 7, eighth
        TabNote(3, 6, 2, 59, 0.9, 2, 9, technique="h", legato=True),  # hammer to 9
        TabNote(4, 8, 8, 52, 0.9, 1, 7),  # chord: E3 + G#3 + B3, half note
        TabNote(5, 8, 8, 56, 0.9, 2, 6),
        TabNote(6, 8, 8, 59, 0.9, 3, 4),
        TabNote(7, 20, 4, 64, 0.8, 5, 0),  # bar 2, after a rest
    ]
    return Tablature(STD, 0, g, notes, "guitar", "Export test")


def test_split_duration():
    assert [d[0] for d in split_duration(16)] == [16]
    assert [d[0] for d in split_duration(20)] == [16, 4]
    assert [(d[1], d[2]) for d in split_duration(24)] == [("quarter", True)]
    assert sum(d[0] for d in split_duration(60)) == 60


def test_bar_slots_fill_each_bar(tab):
    for slots in bar_slots(tab):
        assert sum(s.length for s in slots) == tab.grid.ticks_per_bar


def test_txt(tab, tmp_path):
    p = export(tab, tmp_path / "x.txt")
    text = p.read_text(encoding="utf-8")
    assert "Tempo: 120 BPM" in text and "h9" in text


def test_midi_roundtrip(tab, tmp_path):
    p = export(tab, tmp_path / "x.mid")
    mid = mido.MidiFile(str(p))
    ons = [m for m in mid.tracks[1] if m.type == "note_on" and m.velocity > 0]
    assert sorted(m.note for m in ons) == sorted(n.pitch for n in tab.notes)
    tempos = [m for m in mid.tracks[0] if m.type == "set_tempo"]
    assert round(mido.tempo2bpm(tempos[0].tempo)) == 120
    # first note on at 0, second at one beat
    abs_t, starts = 0, []
    for m in mid.tracks[1]:
        abs_t += m.time
        if m.type == "note_on" and m.velocity > 0:
            starts.append(abs_t)
    assert starts[0] == 0 and starts[1] == mid.ticks_per_beat


def test_musicxml_is_valid_and_has_tab(tab, tmp_path):
    p = export(tab, tmp_path / "x.musicxml")
    root = ET.parse(p).getroot()
    assert root.tag == "score-partwise"
    assert root.find(".//clef[@number='2']/sign").text == "TAB"
    assert len(root.findall(".//staff-tuning")) == 6
    tech = root.findall(".//technical")
    pairs = {(int(t.find("string").text), int(t.find("fret").text)) for t in tech}
    assert (6, 0) in pairs and (4, 9) in pairs and (1, 0) in pairs  # MusicXML string 1 = high e
    assert root.find(".//hammer-on[@type='start']") is not None
    # every measure's voice-1 durations add up to a full bar (16 divisions per quarter)
    for m in root.findall(".//measure"):
        total = sum(int(n.find("duration").text) for n in m.findall("note")
                    if n.find("voice").text == "1" and n.find("chord") is None)
        assert total == 64


def test_gp5_roundtrip(tab, tmp_path):
    guitarpro = pytest.importorskip("guitarpro")
    p = export(tab, tmp_path / "x.gp5")
    song = guitarpro.parse(str(p))
    track = song.tracks[0]
    assert [s.value for s in track.strings] == [64, 59, 55, 50, 45, 40]
    assert song.tempo == 120
    notes = [(n.string, n.value) for m in track.measures for v in m.voices for b in v.beats for n in b.notes
             if n.type != guitarpro.NoteType.tie]
    assert (6, 0) in notes and (4, 9) in notes and (1, 0) in notes
    hammers = [n for m in track.measures for v in m.voices for b in v.beats for n in b.notes if n.effect.hammer]
    assert len(hammers) == 1 and hammers[0].value == 7


def test_unknown_extension(tab, tmp_path):
    with pytest.raises(ValueError):
        export(tab, tmp_path / "x.pdf")


def test_preview_synth(tab):
    y = render_preview(tab, sr=8000)
    assert y.dtype == np.float32 and np.max(np.abs(y)) <= 0.81
    assert len(y) > 8000 * 2  # covers 2 bars at 120 BPM
