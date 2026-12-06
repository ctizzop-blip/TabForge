import numpy as np

from tabforge.core.techniques import detect_techniques
from tabforge.core.types import TabNote


def n(i, start, string, fret, legato=False, glide=False, dur=2, conf=0.9):
    return TabNote(i, start, dur, 40 + fret, conf, string, fret, legato=legato, glide=glide)


def test_hammer_and_pull():
    notes = [n(1, 0, 0, 5), n(2, 2, 0, 7, legato=True), n(3, 4, 0, 5, legato=True)]
    detect_techniques(notes)
    assert [x.technique for x in notes] == ["", "h", "p"]


def test_slides_need_glide():
    notes = [n(1, 0, 0, 5), n(2, 2, 0, 9, legato=True, glide=True), n(3, 4, 0, 7, legato=True, glide=True)]
    detect_techniques(notes)
    assert [x.technique for x in notes] == ["", "/", "\\"]


def test_conservative_cases_get_no_mark():
    cases = [
        [n(1, 0, 0, 5), n(2, 2, 0, 7)],  # plucked again (not legato)
        [n(1, 0, 0, 5), n(2, 2, 1, 7, legato=True)],  # different string
        [n(1, 0, 0, 5, dur=1), n(2, 2, 0, 7, legato=True)],  # gap between the notes
        [n(1, 0, 0, 5, conf=0.2), n(2, 2, 0, 7, legato=True)],  # low confidence
        [n(1, 0, 0, 1), n(2, 2, 0, 9, legato=True)],  # too far for a hammer-on, no glide
        [n(1, 0, 0, 5), n(2, 2, 0, 7, legato=True), n(3, 2, 1, 7)],  # destination is a chord
    ]
    for notes in cases:
        detect_techniques(notes)
        assert all(x.technique == "" for x in notes), notes


def test_disabled():
    notes = [n(1, 0, 0, 5), n(2, 2, 0, 7, legato=True)]
    detect_techniques(notes, enabled=False)
    assert notes[1].technique == ""
