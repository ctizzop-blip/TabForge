"""Exporters: ASCII text, MIDI, MusicXML (MuseScore) and Guitar Pro 5."""

from __future__ import annotations

from pathlib import Path

from ..render import render_ascii
from ..types import Tablature

EXPORT_FORMATS = {
    ".txt": "ASCII tab (*.txt)",
    ".mid": "MIDI (*.mid)",
    ".musicxml": "MusicXML (*.musicxml)",
    ".gp5": "Guitar Pro 5 (*.gp5)",
}


def export(tab: Tablature, path: str | Path, *, techniques: bool = True) -> Path:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".midi":
        ext = ".mid"
    if ext == ".xml":
        ext = ".musicxml"
    if ext == ".txt":
        path.write_text(render_ascii(tab, techniques=techniques).text, encoding="utf-8")
    elif ext == ".mid":
        from .midi import write_midi

        write_midi(tab, path)
    elif ext == ".musicxml":
        from .musicxml import write_musicxml

        write_musicxml(tab, path, techniques=techniques)
    elif ext == ".gp5":
        from .gp5 import write_gp5

        write_gp5(tab, path, techniques=techniques)
    else:
        raise ValueError(f"Unknown export format '{path.suffix}'. Use one of: {', '.join(EXPORT_FORMATS)}")
    return path
