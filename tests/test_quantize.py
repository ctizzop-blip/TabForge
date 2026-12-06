import numpy as np

from tabforge.core.quantize import quantize
from tabforge.core.tempo import make_grid
from tabforge.core.types import BeatGrid, NoteEvent


def ev(start, end, pitch, conf=0.9):
    return NoteEvent(start, end, pitch, conf)


def test_uniform_grid_time_tick_roundtrip():
    g = BeatGrid(np.array([1.0, 1.5]), 120.0, 4, 4, 4, 0)
    assert np.isclose(g.time_to_tick(1.0), 0)
    assert np.isclose(g.time_to_tick(1.125), 1)  # one 16th at 120 BPM
    assert np.isclose(g.time_to_tick(3.0), 16)  # one 4/4 bar later
    assert np.isclose(g.tick_to_time(16), 3.0)
    assert np.isclose(g.time_to_tick(0.5), -4)  # extrapolates before the first beat


def test_tracked_grid_follows_tempo_changes():
    beats = np.array([0.0, 0.5, 1.0, 1.6, 2.2, 2.8])  # speeds down after beat 2
    g = BeatGrid(beats, 100.0, 4, 4, 4, 0)
    assert np.isclose(g.time_to_tick(1.6), 12)
    assert np.isclose(g.time_to_tick(1.9), 14)
    assert np.allclose(g.tick_to_time(g.time_to_tick(np.array([0.3, 1.3, 2.5]))), [0.3, 1.3, 2.5])


def test_snap_and_durations():
    g = BeatGrid(np.array([0.0, 0.5]), 120.0)
    notes = [ev(0.01, 0.49, 40), ev(0.52, 0.74, 42), ev(0.98, 1.02, 43)]
    q = quantize(notes, g)
    assert [(n.start, n.duration, n.pitch) for n in q] == [(0, 4, 40), (4, 2, 42), (8, 1, 43)]
    assert [n.id for n in q] == [1, 2, 3]


def test_confidence_filter():
    g = BeatGrid(np.array([0.0, 0.5]), 120.0)
    q = quantize([ev(0, 0.5, 40, 0.9), ev(0.5, 1.0, 41, 0.2)], g, min_confidence=0.3)
    assert [n.pitch for n in q] == [40]


def test_duplicates_merge_and_retrigger_truncates():
    g = BeatGrid(np.array([0.0, 0.5]), 120.0)
    q = quantize([ev(0.0, 0.5, 40, 0.6), ev(0.02, 0.3, 40, 0.8), ev(0.0, 2.0, 45), ev(0.5, 1.0, 45)], g)
    e2 = [n for n in q if n.pitch == 40]
    assert len(e2) == 1 and e2[0].confidence == 0.8 and e2[0].duration == 4
    a2 = sorted((n for n in q if n.pitch == 45), key=lambda n: n.start)
    assert a2[0].duration == 4  # cut where the same pitch is struck again


def test_max_polyphony_keeps_most_confident():
    g = BeatGrid(np.array([0.0, 0.5]), 120.0)
    q = quantize([ev(0, 0.5, p, c) for p, c in [(40, 0.9), (45, 0.3), (50, 0.8), (55, 0.5)]], g, max_polyphony=2)
    assert sorted(n.pitch for n in q) == [40, 50]


def test_make_grid_places_first_note_in_first_bar():
    notes = [ev(5.0, 5.4, 40), ev(5.5, 6.0, 42)]
    g = make_grid(notes, np.array([0.0, 0.5, 1.0, 1.5]), 120.0)
    first = quantize(notes, g)[0]
    assert 0 <= first.start < g.ticks_per_bar


def test_bpm_override_and_time_signature():
    notes = [ev(0.0, 0.3, 40), ev(1.0, 1.3, 42)]
    g = make_grid(notes, np.array([0.0, 0.5, 1.0]), 120.0, bpm_override=60, time_sig=(3, 4))
    assert g.bpm == 60 and g.ticks_per_bar == 12
    q = quantize(notes, g)
    assert q[1].start - q[0].start == 4  # one second = one beat at 60 BPM
    g68 = make_grid(notes, np.array([0.0, 0.5]), 120.0, time_sig=(6, 8))
    assert g68.ticks_per_bar == 12
    g8 = make_grid(notes, np.array([0.0, 0.5]), 120.0, subdivision=2)
    assert g8.ticks_per_bar == 8
