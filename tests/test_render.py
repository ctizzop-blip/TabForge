import numpy as np

from tabforge.core.pipeline import TabOptions, tab_from_events
from tabforge.core.render import DISCLAIMER, render_ascii
from tabforge.core.tuning import get_tuning
from tabforge.core.types import BeatGrid, NoteEvent, TabNote, Tablature

STD = get_tuning("guitar", "Standard E")


def simple_tab(notes, tuning=STD, bpm=120.0, sig=(4, 4)):
    g = BeatGrid(np.array([0.0, 60 / bpm]), bpm, 4, sig[0], sig[1], 0)
    return Tablature(tuning, 0, g, notes, "guitar", "Test")


def tn(i, start, string, fret, pitch=None, tech=""):
    return TabNote(i, start, 2, pitch or STD.pitches[string] + fret, 0.9, string, fret, technique=tech)


def string_lines(text):
    return [l for l in text.splitlines() if len(l) > 1 and l[1] == "|" or l[:2] in ("Eb",)]


def test_header_shows_tempo_tuning_and_disclaimer():
    r = render_ascii(simple_tab([tn(1, 0, 0, 3)], bpm=97))
    assert "Tempo: 97 BPM" in r.text
    assert "Time: 4/4" in r.text
    assert "Standard E" in r.text
    assert DISCLAIMER in r.text


def test_string_names_order_and_bar_lines():
    r = render_ascii(simple_tab([tn(1, 0, 0, 3), tn(2, 16, 5, 12)]))
    lines = string_lines(r.text)
    assert [l[0] for l in lines] == ["e", "B", "G", "D", "A", "E"]  # highest string on top
    # two bars -> 3 bar lines per string line, all lines the same length
    assert all(l.count("|") == 3 for l in lines)
    assert len({len(l) for l in lines}) == 1


def test_frets_appear_in_the_right_column():
    r = render_ascii(simple_tab([tn(1, 0, 0, 3), tn(2, 4, 1, 10), tn(3, 4, 0, 5)]))
    lines = string_lines(r.text)
    low_e, a = lines[-1], lines[-2]
    assert low_e.startswith("E|3-")
    # tick 4 column is aligned on both strings even with a two-digit fret
    assert a.index("10") == low_e.index("5")


def test_spans_map_back_to_notes():
    tab = simple_tab([tn(7, 0, 0, 3), tn(8, 4, 1, 10)])
    r = render_ascii(tab)
    lines = r.text.splitlines()
    for span in r.spans:
        note = tab.note_by_id(span.note_id)
        assert lines[span.line][span.col_start:span.col_end] == str(note.fret)
        assert r.note_at(span.line, span.col_start) == span.note_id
    assert r.note_at(0, 0) is None


def test_technique_marks_toggle():
    notes = [tn(1, 0, 2, 5), tn(2, 2, 2, 7, tech="h"), tn(3, 4, 2, 5, tech="p"), tn(4, 6, 2, 9, tech="/")]
    on = render_ascii(simple_tab(notes), techniques=True).text
    off = render_ascii(simple_tab(notes), techniques=False).text
    d_on = [l for l in on.splitlines() if l.startswith("D|")][0]
    d_off = [l for l in off.splitlines() if l.startswith("D|")][0]
    assert "h7" in d_on and "p5" in d_on and "/9" in d_on
    assert "h" not in d_off[2:] and "/" not in d_off


def test_wraps_to_width_and_numbers_bars():
    notes = [tn(i + 1, i * 16, 0, i % 5) for i in range(10)]
    r = render_ascii(simple_tab(notes), width=80)
    lines = string_lines(r.text)
    assert all(len(l) <= 80 for l in lines)
    assert "10" in r.text  # bar number of the last bar


def test_three_four_bar_length():
    r = render_ascii(simple_tab([tn(1, 0, 0, 0), tn(2, 12, 0, 1)], sig=(3, 4)))
    low = string_lines(r.text)[-1]
    assert low.split("|")[1] == "0" + "-" * 23  # 12 slots of 2 characters


def test_tick_positions_cover_every_tick():
    tab = simple_tab([tn(1, 0, 0, 0), tn(2, 20, 0, 1)])
    r = render_ascii(tab)
    assert set(range(2 * 16)) <= set(r.tick_positions)


def test_pipeline_tab_from_events_renders():
    events = [NoteEvent(0.0, 0.5, 40, 0.9), NoteEvent(0.5, 1.0, 45, 0.9), NoteEvent(1.0, 1.5, 50, 0.9)]
    tab = tab_from_events(events, np.array([0.0, 0.5, 1.0, 1.5]), 120.0, TabOptions(STD))
    text = render_ascii(tab).text
    assert "E|0" in text
