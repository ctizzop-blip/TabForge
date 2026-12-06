"""GUI smoke tests (offscreen Qt). They drive the real main window and worker thread."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from conftest import make_sequence  # noqa: E402

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qtbot, tmp_path):
    from PySide6.QtGui import QIcon

    from tabforge.gui.main_window import MainWindow
    from tabforge.paths import build_paths

    paths = build_paths(tmp_path / "usb")  # portable layout in a temp folder
    paths.ensure()
    w = MainWindow(paths, QIcon())
    qtbot.addWidget(w)
    w.sep_check.setChecked(False)
    yield w
    w.close()


def test_title_shows_edition(window):
    assert "TabForge 1.0.0" in window.windowTitle()
    assert "Edition" in window.windowTitle()


def test_rejects_unsupported_file(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    bad = tmp_path / "x.flac"
    bad.write_bytes(b"fLaC")
    assert not window.load_file(str(bad))
    assert shown and "not supported" in shown[0]
    assert window.file_path is None


def test_full_analysis_edit_and_filter(window, qtbot, wav_factory, tmp_path):
    src = wav_factory("bass.wav", make_sequence([([p], 1) for p in [28, 33, 38, 43, 31, 36]], gain=0.3))
    window.inst_combo.setCurrentIndex(window.inst_combo.findData("bass"))
    assert window.load_file(str(src))
    window.start_analysis()
    assert window._thread is not None and not window.analyze_btn.isEnabled()  # UI stays responsive
    qtbot.waitUntil(lambda: window.raw is not None, timeout=120_000)
    qtbot.waitUntil(lambda: window._thread is None, timeout=10_000)
    assert window.tab is not None and len(window.tab.notes) == 6
    text = window.view.toPlainText()
    assert "Tempo:" in text and "G|" in text

    # click-to-edit path: move the first note (A1 open? E1 open) to another position, then delete one
    first = min(window.tab.notes, key=lambda n: n.start)
    window.overrides[(first.start, first.pitch)] = None
    window.rebuild_tab()
    assert len(window.tab.notes) == 5
    second = min(window.tab.notes, key=lambda n: n.start)  # A1, open A string
    window.overrides[(second.start, second.pitch)] = (0, 5)  # E string, 5th fret
    window.rebuild_tab()
    moved = min(window.tab.notes, key=lambda n: n.start)
    assert (moved.string, moved.fret, moved.edited) == (0, 5, True)

    # the click map points at real notes
    span = window.view.result.spans[0]
    assert window.view.result.note_at(span.line, span.col_start) == span.note_id

    # confidence filter hides everything at the top of the range
    window.conf_slider.setValue(95)
    qtbot.waitUntil(lambda: len(window.tab.notes) < 5, timeout=5000)

    # export every format
    from tabforge.core.export import export

    for ext in (".txt", ".mid", ".musicxml", ".gp5"):
        assert export(window.tab, tmp_path / f"o{ext}").exists()


def test_settings_persist_in_portable_ini(window, tmp_path):
    window.inst_combo.setCurrentIndex(window.inst_combo.findData("bass5"))
    window.capo_spin.setValue(3)
    window._save_settings()
    ini = window.paths.settings_file
    assert ini.exists() and ini.parent == tmp_path / "usb" / "data"
    assert "bass5" in ini.read_text()


def test_note_editor_dialog(window, qtbot):
    import numpy as np

    from tabforge.core.tuning import get_tuning
    from tabforge.core.types import BeatGrid, TabNote, Tablature
    from tabforge.gui.note_editor import NoteEditDialog

    tun = get_tuning("guitar", "Standard E")
    tab = Tablature(tun, 0, BeatGrid(np.array([0.0, 0.5]), 120.0), [TabNote(1, 0, 4, 45, 0.8, 1, 0)])
    dlg = NoteEditDialog(tab, tab.notes[0])
    qtbot.addWidget(dlg)
    dlg.string.setCurrentIndex(dlg.string.findData(0))
    dlg.fret.setValue(5)
    assert dlg.chosen() == (0, 5)
    assert "A2" in dlg.result_label.text()
