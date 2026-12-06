"""Note-name parsing, tuning presets and instruments."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import TabForgeError

PITCH_CLASSES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# letter, optional accidental (#, b, ♯, ♭; may be doubled), optional octave (may be negative)
_TOKEN = re.compile(r"([A-Ga-g])(##|bb|#|b|♯|♭)?(-?\d+)?")


class TuningError(TabForgeError):
    pass


def midi_to_name(midi: int, flats: bool = False, octave: bool = True) -> str:
    names = FLAT_NAMES if flats else SHARP_NAMES
    name = names[midi % 12]
    return f"{name}{midi // 12 - 1}" if octave else name


def note_to_midi(token: str) -> int:
    """Parse a single note with octave, e.g. 'E2', 'F#3', 'Bb1' -> MIDI number."""
    m = _TOKEN.fullmatch(token.strip())
    if not m or m.group(3) is None:
        raise TuningError(f"Not a note with octave: {token!r}")
    return _pc(m.group(1), m.group(2)) + (int(m.group(3)) + 1) * 12


def _pc(letter: str, acc: str | None) -> int:
    pc = PITCH_CLASSES[letter.upper()]
    if acc:
        pc += {"#": 1, "♯": 1, "##": 2, "b": -1, "♭": -1, "bb": -2}[acc]
    return pc


def tokenize_notes(text: str) -> list[tuple[int, int | None]]:
    """Split 'E A D G B E', 'E2,A2,...' or 'EADGBe' into (pitch class, octave|None).

    A lowercase 'b' directly after a note letter is a flat ('Eb'); an uppercase
    'B' is always the note B. Separators (spaces, commas, dashes, slashes) are optional.
    """
    cleaned = re.sub(r"[\s,;/|]+", " ", text.strip())
    out: list[tuple[int, int | None]] = []
    pos = 0
    while pos < len(cleaned):
        if cleaned[pos] == " ":
            pos += 1
            continue
        m = _TOKEN.match(cleaned, pos)
        if not m:
            raise TuningError(f"Can't read note at '{cleaned[pos:pos + 6]}' in tuning {text!r}")
        out.append((_pc(m.group(1), m.group(2)) % 12, int(m.group(3)) if m.group(3) else None))
        pos = m.end()
    return out


def parse_tuning(text: str, reference_low: int = 40) -> list[int]:
    """Parse a tuning string into MIDI pitches, lowest string first.

    Octaves may be omitted: the first string is placed in the octave closest to
    ``reference_low`` (E2=40 for guitar, E1=28 for bass) and every following
    string is the nearest pitch above the previous string (strings ascend).
    Tunings given high-to-low with octaves (e.g. 'E4 B3 G3 D3 A2 E2') are re-sorted.
    """
    tokens = tokenize_notes(text)
    if not 3 <= len(tokens) <= 9:
        raise TuningError(f"A tuning needs 3–9 strings, got {len(tokens)} in {text!r}")
    if all(o is not None for _, o in tokens):
        pitches = [pc + (o + 1) * 12 for pc, o in tokens]  # type: ignore[operator]
        if pitches == sorted(pitches, reverse=True) and pitches[0] != pitches[-1]:
            pitches.reverse()
        _check_range(pitches, text)
        return pitches
    pitches = []
    for i, (pc, octv) in enumerate(tokens):
        if octv is not None:
            p = pc + (octv + 1) * 12
        elif i == 0:
            p = min((pc + 12 * k for k in range(11)), key=lambda c: (abs(c - reference_low), c))
        else:
            p = pitches[-1] + ((pc - pitches[-1]) % 12 or 12)
        pitches.append(p)
    _check_range(pitches, text)
    return pitches


def _check_range(pitches: list[int], text: str) -> None:
    if min(pitches) < 12 or max(pitches) > 96:
        raise TuningError(f"Tuning {text!r} is outside the playable range")
    for a, b in zip(pitches, pitches[1:]):
        if b < a:
            raise TuningError(f"Strings in {text!r} must go from lowest to highest")


@dataclass(frozen=True)
class Instrument:
    key: str
    label: str
    strings: int
    reference_low: int  # MIDI note used to guess octaves of custom tunings
    max_fret: int
    midi_program: int  # General MIDI program (0-based)
    is_bass: bool


INSTRUMENTS: dict[str, Instrument] = {
    "guitar": Instrument("guitar", "Guitar (6-string)", 6, 40, 24, 25, False),
    "bass": Instrument("bass", "Bass (4-string)", 4, 28, 24, 33, True),
    "bass5": Instrument("bass5", "Bass (5-string)", 5, 23, 24, 33, True),
}

PRESETS: dict[str, dict[str, str]] = {
    "guitar": {
        "Standard E": "E2 A2 D3 G3 B3 E4",
        "Drop D": "D2 A2 D3 G3 B3 E4",
        "Eb Standard": "Eb2 Ab2 Db3 Gb3 Bb3 Eb4",
        "D Standard": "D2 G2 C3 F3 A3 D4",
        "DADGAD": "D2 A2 D3 G3 A3 D4",
        "Open G": "D2 G2 D3 G3 B3 D4",
    },
    "bass": {
        "Standard EADG": "E1 A1 D2 G2",
        "Drop D": "D1 A1 D2 G2",
    },
    "bass5": {
        "5-string BEADG": "B0 E1 A1 D2 G2",
    },
}


@dataclass(frozen=True)
class Tuning:
    name: str
    pitches: tuple[int, ...]  # lowest string first
    flats: bool = False  # spell string names with flats (Eb, Ab...)

    @property
    def n_strings(self) -> int:
        return len(self.pitches)

    def string_labels(self) -> list[str]:
        """Labels for each string, lowest first. Uses flats if the tuning name does,
        and lowercases the top string when it repeats the bottom string's letter."""
        labels = [midi_to_name(p, flats=self.flats, octave=False) for p in self.pitches]
        if len(labels) > 1 and labels[-1] == labels[0]:
            labels[-1] = labels[-1][0].lower() + labels[-1][1:]
        return labels

    def describe(self) -> str:
        return f"{self.name} ({' '.join(midi_to_name(p) for p in self.pitches)})"


def get_tuning(instrument: str, spec: str) -> Tuning:
    """Resolve a preset name (case-insensitive) or a custom note list for an instrument."""
    inst = INSTRUMENTS[instrument]
    for name, notes in PRESETS.get(instrument, {}).items():
        if spec.strip().lower() in (name.lower(), name.lower().replace(" ", "")):
            return _make(name, notes)
    # also accept short preset aliases like "EADG" / "BEADG" / "standard"
    compact = re.sub(r"[\s,]+", "", spec).upper()
    for name, notes in PRESETS.get(instrument, {}).items():
        letters = "".join(re.sub(r"\d", "", n) for n in notes.split()).upper()
        if compact == letters:
            return _make(name, notes)
    if spec.strip().lower() in ("standard", "std", ""):
        name, notes = next(iter(PRESETS[instrument].items()))
        return _make(name, notes)
    return _make("Custom", spec, inst.reference_low)


def _uses_flats(text: str) -> bool:
    return bool(re.search(r"[A-Ga-g](b|\u266d)", text))


def _make(name: str, notes: str, reference_low: int = 40) -> Tuning:
    return Tuning(name, tuple(parse_tuning(notes, reference_low)), _uses_flats(notes))


def default_tuning(instrument: str) -> Tuning:
    return get_tuning(instrument, "standard")
