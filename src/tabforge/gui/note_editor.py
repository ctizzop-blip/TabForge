"""Dialog to change a note's string/fret or delete it."""

from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton, QSpinBox,
                               QVBoxLayout)

from ..core.tuning import midi_to_name
from ..core.types import TabNote, Tablature


class NoteEditDialog(QDialog):
    SAVE, DELETE = 1, 2

    def __init__(self, tab: Tablature, note: TabNote, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit note")
        self.tab, self.note = tab, note
        self.action = 0
        labels = tab.tuning.string_labels()
        lay = QVBoxLayout(self)
        t = float(tab.grid.tick_to_time(note.start))
        bar = note.start // tab.grid.ticks_per_bar + 1
        info = QLabel(f"Bar {bar}, {t:.2f} s — detected {midi_to_name(note.pitch, tab.tuning.flats)} "
                      f"(confidence {note.confidence:.0%})")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.string = QComboBox()
        for s in reversed(range(tab.tuning.n_strings)):  # show highest string first, like the tab
            self.string.addItem(f"{labels[s]}  ({midi_to_name(tab.tuning.pitches[s], tab.tuning.flats)})", s)
        self.string.setCurrentIndex(self.string.findData(note.string))
        self.fret = QSpinBox()
        self.fret.setRange(0, tab.max_fret - tab.capo)
        self.fret.setValue(max(note.fret, 0))
        self.result_label = QLabel()
        form.addRow("String", self.string)
        form.addRow("Fret" + (f" (above capo {tab.capo})" if tab.capo else ""), self.fret)
        form.addRow("Sounds as", self.result_label)
        lay.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        delete = QPushButton("Delete note")
        buttons.addButton(delete, QDialogButtonBox.ButtonRole.DestructiveRole)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        delete.clicked.connect(self._delete)
        lay.addWidget(buttons)
        self.string.currentIndexChanged.connect(self._update)
        self.fret.valueChanged.connect(self._update)
        self._update()

    def chosen(self) -> tuple[int, int]:
        return int(self.string.currentData()), int(self.fret.value())

    def _update(self) -> None:
        s, f = self.chosen()
        pitch = self.tab.tuning.pitches[s] + self.tab.capo + f
        txt = midi_to_name(pitch, self.tab.tuning.flats)
        if pitch != self.note.pitch:
            txt += f"  (was {midi_to_name(self.note.pitch, self.tab.tuning.flats)})"
        clash = [n for n in self.tab.notes if n.start == self.note.start and n.string == s and n.id != self.note.id]
        if clash:
            txt += "  ⚠ another note uses this string here; it will be moved to another string (or dropped)"
        self.result_label.setText(txt)

    def _save(self) -> None:
        self.action = self.SAVE
        self.accept()

    def _delete(self) -> None:
        self.action = self.DELETE
        self.accept()
