import pytest

from tabforge.core.tuning import (INSTRUMENTS, PRESETS, TuningError, get_tuning, midi_to_name, note_to_midi,
                                  parse_tuning)


def test_note_to_midi():
    assert note_to_midi("E2") == 40
    assert note_to_midi("A4") == 69
    assert note_to_midi("Eb2") == 39
    assert note_to_midi("F#3") == 54
    assert note_to_midi("B0") == 23
    with pytest.raises(TuningError):
        note_to_midi("H2")


def test_midi_to_name():
    assert midi_to_name(40) == "E2"
    assert midi_to_name(39, flats=True) == "Eb2"
    assert midi_to_name(61, octave=False) == "C#"


@pytest.mark.parametrize("text,expected", [
    ("E2 A2 D3 G3 B3 E4", [40, 45, 50, 55, 59, 64]),
    ("E4 B3 G3 D3 A2 E2", [40, 45, 50, 55, 59, 64]),  # high-to-low gets re-sorted
    ("E A D G B E", [40, 45, 50, 55, 59, 64]),
    ("EADGBe", [40, 45, 50, 55, 59, 64]),
    ("E,A,D,G,B,E", [40, 45, 50, 55, 59, 64]),
    ("DADGAD", [38, 45, 50, 55, 57, 62]),
    ("D G D G B D", [38, 43, 50, 55, 59, 62]),
    ("Eb Ab Db Gb Bb Eb", [39, 44, 49, 54, 58, 63]),
    ("C# F# B E G# C#", [37, 42, 47, 52, 56, 61]),
])
def test_parse_guitar_tunings(text, expected):
    assert parse_tuning(text, reference_low=40) == expected


def test_parse_bass_octave_inference():
    assert parse_tuning("EADG", reference_low=28) == [28, 33, 38, 43]
    assert parse_tuning("BEADG", reference_low=23) == [23, 28, 33, 38, 43]


@pytest.mark.parametrize("bad", ["", "XYZ", "E A", "E2 A2 D3 G3 B3 E4 A4 D5 G5 C6", "E5 A2 D3"])
def test_parse_rejects_bad(bad):
    with pytest.raises(TuningError):
        parse_tuning(bad)


def test_all_presets_parse_with_matching_string_count():
    for inst, presets in PRESETS.items():
        for name in presets:
            t = get_tuning(inst, name)
            assert t.n_strings == INSTRUMENTS[inst].strings, (inst, name)


def test_get_tuning_aliases():
    assert get_tuning("bass", "EADG").name == "Standard EADG"
    assert get_tuning("bass5", "BEADG").pitches == (23, 28, 33, 38, 43)
    assert get_tuning("guitar", "drop d").pitches[0] == 38
    assert get_tuning("guitar", "standard").name == "Standard E"
    custom = get_tuning("guitar", "C G C F A D")
    assert custom.name == "Custom" and custom.pitches[0] == 36


def test_string_labels():
    assert get_tuning("guitar", "Standard E").string_labels() == ["E", "A", "D", "G", "B", "e"]
    assert get_tuning("guitar", "Eb Standard").string_labels()[:2] == ["Eb", "Ab"]
    assert get_tuning("bass", "EADG").string_labels() == ["E", "A", "D", "G"]
