from tabforge.core.fretting import FretCosts, assign_frets, check_shape, event_states, positions_for_pitch
from tabforge.core.tuning import get_tuning
from tabforge.core.types import TabNote

STD = get_tuning("guitar", "Standard E")
BASS = get_tuning("bass", "EADG")


def notes_from(seq, step=2, conf=0.9):
    """seq: list of pitch lists, one event per step ticks."""
    out, i = [], 1
    for k, pitches in enumerate(seq):
        for p in pitches:
            out.append(TabNote(id=i, start=k * step, duration=step, pitch=p, confidence=conf))
            i += 1
    return out


def placed_frets(notes):
    return [(n.pitch, n.string, n.fret) for n in sorted(notes, key=lambda n: (n.start, n.pitch))]


def test_positions_for_pitch():
    # E4 (64): open high e, B string 5, G 9, D 14, A 19, E 24
    assert positions_for_pitch(64, STD, 0, 24) == [(0, 24), (1, 19), (2, 14), (3, 9), (4, 5), (5, 0)]
    assert positions_for_pitch(39, STD, 0, 24) == []  # below low E
    # capo 2: frets counted from the capo, low E string now sounds F#2
    assert positions_for_pitch(42, STD, 2, 24) == [(0, 0)]


def test_every_note_gets_valid_position():
    seq = [[40], [45], [50], [55], [59], [64], [67], [72]]
    placed, dropped = assign_frets(notes_from(seq), STD)
    assert dropped == 0
    for n in placed:
        assert STD.pitches[n.string] + n.fret == n.pitch
        assert 0 <= n.fret <= 24


def test_chord_notes_on_different_strings_and_playable():
    # E major (open), A major, G major
    seq = [[40, 47, 52, 56, 59, 64], [45, 52, 57, 61, 64], [43, 47, 50, 55, 59, 67]]
    placed, dropped = assign_frets(notes_from(seq, step=4), STD)
    assert dropped == 0
    for t in (0, 4, 8):
        chord = [n for n in placed if n.start == t]
        strings = [n.string for n in chord]
        assert len(set(strings)) == len(strings)
        fretted = [n.fret for n in chord if n.fret > 0]
        assert not fretted or max(fretted) - min(fretted) <= 4
    e_major = sorted((n.string, n.fret) for n in placed if n.start == 0)
    assert e_major == [(0, 0), (1, 2), (2, 2), (3, 1), (4, 0), (5, 0)]


def test_scale_stays_in_one_position():
    # A minor pentatonic in 5th position: A3 C4 D4 E4 G4 A4
    seq = [[57], [60], [62], [64], [67], [69]]
    placed, _ = assign_frets(notes_from(seq, step=1), STD)
    frets = [n.fret for n in placed if n.fret > 0]
    assert max(frets) - min(frets) <= 4, placed_frets(placed)


def test_avoids_frets_above_15_when_lower_exists():
    seq = [[64], [65], [67]]  # E4 F4 G4: all playable low on the neck
    placed, _ = assign_frets(notes_from(seq), STD)
    assert all(n.fret <= 15 for n in placed)


def test_high_note_uses_high_fret_when_needed():
    placed, dropped = assign_frets(notes_from([[86]]), STD)  # D6 = 22nd fret on high e
    assert dropped == 0 and placed[0].fret == 22 and placed[0].string == 5


def test_out_of_range_notes_are_dropped():
    placed, dropped = assign_frets(notes_from([[30], [40], [100]]), STD)
    assert dropped == 2 and [n.pitch for n in placed] == [40]


def test_impossible_chord_drops_least_confident_note():
    # E2 + F2 cannot both be on the low E string; F2 only exists on the E string -> one must go
    notes = [TabNote(1, 0, 4, 40, 0.9), TabNote(2, 0, 4, 41, 0.4)]
    placed, dropped = assign_frets(notes, STD)
    assert dropped == 1 and placed[0].pitch == 40


def test_too_many_notes_for_strings():
    notes = [TabNote(i, 0, 4, p, 0.5 + i / 100) for i, p in enumerate([45, 50, 55, 57, 59, 62, 64, 67], 1)]
    placed, dropped = assign_frets(notes, get_tuning("bass", "EADG"))
    assert len(placed) <= 4 and dropped >= 4
    assert len({n.string for n in placed}) == len(placed)


def test_stretch_limit_respected():
    assert check_shape([(0, 1), (1, 5)])
    assert not check_shape([(0, 1), (1, 6)])
    assert not check_shape([(0, 1), (0, 3)])  # same string twice
    assert check_shape([(0, 0), (1, 12)])  # open strings don't count toward the stretch
    for st in event_states([40, 59], STD, 0, 24, FretCosts()):
        fretted = [f for _, f in st.assign if f > 0]
        assert not fretted or max(fretted) - min(fretted) <= 4


def test_capo_frets_relative_to_capo():
    tuning = STD
    placed, _ = assign_frets(notes_from([[42], [47]]), tuning, capo=2)
    for n in placed:
        assert tuning.pitches[n.string] + 2 + n.fret == n.pitch
    assert placed[0].fret == 0  # F#2 is the "open" low string with capo 2


def test_bass_line_prefers_open_low_position():
    seq = [[28], [33], [38], [43], [31], [36]]  # E1 A1 D2 G2 G1 C2
    placed, _ = assign_frets(notes_from(seq), BASS)
    assert [(n.string, n.fret) for n in placed] == [(0, 0), (1, 0), (2, 0), (3, 0), (0, 3), (1, 3)]


def test_edited_notes_keep_their_position():
    notes = notes_from([[64], [66]])
    notes[0].string, notes[0].fret, notes[0].edited = 2, 14, True  # user moved E4 to G string 14th fret
    placed, _ = assign_frets(notes, STD)
    assert (placed[0].string, placed[0].fret) == (2, 14)
    # the next note follows the hand up the neck rather than jumping back
    assert placed[1].fret >= 9


def test_rest_makes_position_shift_cheaper():
    c = FretCosts()
    from tabforge.core.fretting import _transition
    import numpy as np

    close = _transition(np.array([2.0]), np.array([12.0]), 0.0, c)[0, 0]
    rested = _transition(np.array([2.0]), np.array([12.0]), 2.0, c)[0, 0]
    assert rested < close


def test_long_sequence_is_fast():
    import time

    seq = [[40 + (k * 7) % 24] for k in range(3000)]
    t = time.time()
    placed, _ = assign_frets(notes_from(seq, step=1), STD)
    assert len(placed) == 3000
    assert time.time() - t < 10
