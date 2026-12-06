"""End-to-end detection on synthetic audio: plucked tones at known pitches."""

import numpy as np
import pytest

from conftest import demucs_installed, make_sequence
from tabforge.core.errors import CancelledError
from tabforge.core.pipeline import AnalysisOptions, CancelToken, TabOptions, analyze, build_tab
from tabforge.core.render import render_ascii
from tabforge.core.tuning import get_tuning

BASS_LINE = [28, 33, 38, 43, 33, 36, 40, 43, 31, 31, 35, 36]
MELODY = [55, 57, 59, 62, 64, 67, 69, 72]


def onset_pitches(tab):
    return [n.pitch for n in sorted(tab.notes, key=lambda n: (n.start, n.pitch))]


def test_bass_pyin_detects_known_pitches(wav_factory):
    path = wav_factory("bass.wav", make_sequence([([p], 1) for p in BASS_LINE], gain=0.3))
    tuning = get_tuning("bass", "EADG")
    raw = analyze(path, AnalysisOptions("bass", separate=False, tuning=tuning))
    assert raw.method == "pyin"
    tab = build_tab(raw, TabOptions(tuning))
    assert onset_pitches(tab) == BASS_LINE
    # one note per beat -> 4 ticks apart on the 1/16 grid
    starts = sorted(n.start for n in tab.notes)
    assert np.all(np.diff(starts) == 4)
    assert abs(raw.bpm - 120) < 8
    for n in tab.notes:
        assert tuning.pitches[n.string] + n.fret == n.pitch


def test_bass_basic_pitch_fallback(wav_factory):
    path = wav_factory("bass2.wav", make_sequence([([p], 1) for p in BASS_LINE[:6]], gain=0.3))
    tuning = get_tuning("bass", "EADG")
    raw = analyze(path, AnalysisOptions("bass", separate=False, bass_method="basic-pitch", tuning=tuning))
    assert raw.method == "basic-pitch"
    tab = build_tab(raw, TabOptions(tuning))
    assert onset_pitches(tab) == BASS_LINE[:6]


def test_guitar_melody_and_chords(wav_factory):
    events = [([40, 47, 52, 56, 59, 64], 2), ([45, 52, 57, 61, 64], 2)] + [([p], 1) for p in MELODY]
    path = wav_factory("gtr.wav", make_sequence(events))
    tuning = get_tuning("guitar", "Standard E")
    raw = analyze(path, AnalysisOptions("guitar", separate=False, tuning=tuning))
    tab = build_tab(raw, TabOptions(tuning))
    by_tick = {}
    for n in tab.notes:
        by_tick.setdefault(n.start, set()).add(n.pitch)
    ticks = sorted(by_tick)
    assert by_tick[ticks[0]] == {40, 47, 52, 56, 59, 64}
    assert by_tick[ticks[1]] == {45, 52, 57, 61, 64}
    assert [min(by_tick[t]) for t in ticks[2:]] == MELODY
    e_chord = sorted((n.string, n.fret) for n in tab.notes if n.start == ticks[0])
    assert e_chord == [(0, 0), (1, 2), (2, 2), (3, 1), (4, 0), (5, 0)]
    text = render_ascii(tab).text
    assert "Tempo:" in text


def test_confidence_filter_and_bpm_override_rebuild_fast(wav_factory):
    import time

    path = wav_factory("b3.wav", make_sequence([([p], 1) for p in BASS_LINE[:8]], gain=0.3))
    tuning = get_tuning("bass", "EADG")
    raw = analyze(path, AnalysisOptions("bass", separate=False, tuning=tuning))
    t = time.time()
    all_notes = build_tab(raw, TabOptions(tuning, min_confidence=0.0))
    none = build_tab(raw, TabOptions(tuning, min_confidence=1.01))
    slow = build_tab(raw, TabOptions(tuning, bpm=60))
    assert time.time() - t < 2
    assert len(none.notes) == 0 and len(all_notes.notes) >= 8
    assert slow.grid.bpm == 60
    gaps = np.diff(sorted(n.start for n in slow.notes))
    assert np.all(gaps == 2)  # half a beat at 60 BPM


def test_user_overrides(wav_factory):
    path = wav_factory("b4.wav", make_sequence([([p], 1) for p in [33, 38, 43]], gain=0.3))
    tuning = get_tuning("bass", "EADG")
    raw = analyze(path, AnalysisOptions("bass", separate=False, tuning=tuning))
    tab = build_tab(raw, TabOptions(tuning))
    a, d, g = sorted(tab.notes, key=lambda n: n.start)
    ov = {(a.start, a.pitch): (0, 5), (d.start, d.pitch): None}  # move A to E-string 5th fret, delete D
    tab2 = build_tab(raw, TabOptions(tuning, overrides=ov))
    assert len(tab2.notes) == 2
    first = min(tab2.notes, key=lambda n: n.start)
    assert (first.string, first.fret, first.pitch, first.edited) == (0, 5, 33, True)


def test_cancel(wav_factory):
    path = wav_factory("c.wav", make_sequence([([p], 1) for p in BASS_LINE], gain=0.3))
    token = CancelToken()
    token.cancel()
    with pytest.raises(CancelledError):
        analyze(path, AnalysisOptions("bass", separate=False), cancel=token)


def test_progress_is_monotonic(wav_factory):
    path = wav_factory("p.wav", make_sequence([([p], 1) for p in BASS_LINE[:4]], gain=0.3))
    seen = []
    analyze(path, AnalysisOptions("bass", separate=False), progress=lambda f, m: seen.append(f))
    assert seen[0] == 0.0 and seen[-1] == 1.0
    assert all(b >= a for a, b in zip(seen, seen[1:]))


def test_silence_gives_warning(wav_factory):
    path = wav_factory("silence.wav", np.zeros(44100 * 2))
    raw = analyze(path, AnalysisOptions("guitar", separate=False))
    assert raw.notes == [] and raw.warnings


@pytest.mark.slow
@pytest.mark.skipif(not demucs_installed(), reason="Demucs weights not in models/ (run scripts/fetch_models.py)")
def test_separation_isolates_bass_from_mix(wav_factory):
    """Mix a bass line with a higher 'guitar' part; with separation the bass stem keeps the bass line."""
    bass = make_sequence([([p], 1) for p in BASS_LINE[:8]], gain=0.35)
    gtr = make_sequence([([64, 67, 71], 1)] * 8, gain=0.08)
    n = min(len(bass), len(gtr))
    path = wav_factory("mix.wav", bass[:n] + gtr[:n])
    tuning = get_tuning("bass", "EADG")
    raw = analyze(path, AnalysisOptions("bass", separate=True, tuning=tuning, device="cpu"))
    assert raw.separated
    tab = build_tab(raw, TabOptions(tuning))
    found = onset_pitches(tab)
    hits = sum(1 for p in BASS_LINE[:8] if p in found)
    assert hits >= 6, found
