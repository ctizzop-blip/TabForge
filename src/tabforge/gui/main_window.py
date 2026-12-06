"""TabForge main window."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QProgressBar, QProgressDialog, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QSplitter, QToolButton, QVBoxLayout, QWidget)

from .. import __version__
from ..core.audio import SUPPORTED_EXTENSIONS, check_supported
from ..core.errors import UnsupportedFileError
from ..core.export import EXPORT_FORMATS, export
from ..core.pipeline import AnalysisOptions, TabOptions, build_tab
from ..core.render import DISCLAIMER, render_ascii
from ..core.tuning import INSTRUMENTS, PRESETS, TuningError, get_tuning
from ..core.types import RawAnalysis, Tablature
from ..edition import full_title
from ..paths import AppPaths
from .note_editor import NoteEditDialog
from .player import Player
from .settings import Settings
from .tab_view import TabView
from .worker import AnalysisWorker, DownloadWorker, WarmupWorker, start_in_thread

log = logging.getLogger(__name__)

CUSTOM = "Custom…"
TIME_SIGS = ["4/4", "3/4", "2/4", "6/8", "12/8", "5/4", "7/8"]


class MainWindow(QMainWindow):
    def __init__(self, paths: AppPaths, icon: QIcon) -> None:
        super().__init__()
        self.paths = paths
        self.settings = Settings(paths)
        self.setWindowIcon(icon)
        self.setAcceptDrops(True)
        self.resize(1200, 760)

        self.file_path: Path | None = None
        self.raw: RawAnalysis | None = None
        self.tab: Tablature | None = None
        self.overrides: dict = {}
        self.preview_path: Path | None = None
        self.preview_dirty = True
        self.device_label = "detecting…"
        self._thread: QThread | None = None
        self._worker: AnalysisWorker | None = None
        self._analysis_key = None
        self._play_offset_tick = 0

        self.player = Player(self)
        self.player.positionChanged.connect(self._on_play_position)
        self.player.stateChanged.connect(self._on_play_state)
        self.player.error.connect(lambda m: self.statusBar().showMessage(f"Playback: {m}", 8000))

        self.rebuild_timer = QTimer(self, singleShot=True, interval=150)
        self.rebuild_timer.timeout.connect(self.rebuild_tab)

        self._build_ui()
        self._build_menus()
        self._load_settings()
        self._update_title()
        self._update_enabled()

        self._warm = WarmupWorker()
        self._warm.done.connect(self._on_warm)
        self._warm_thread = start_in_thread(self._warm, self)

    # ================================================================== UI
    def _build_ui(self) -> None:
        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(split)

        side = QWidget()
        side_l = QVBoxLayout(side)
        side_l.setContentsMargins(8, 8, 8, 8)

        g_in = QGroupBox("Audio file")
        l_in = QVBoxLayout(g_in)
        self.file_label = QLabel("No file — click Open or drop a .wav / .mp3 here")
        self.file_label.setWordWrap(True)
        self.open_btn = QPushButton("Open…")
        self.open_btn.clicked.connect(self.open_dialog)
        l_in.addWidget(self.file_label)
        l_in.addWidget(self.open_btn)
        side_l.addWidget(g_in)

        g_inst = QGroupBox("Instrument")
        f_inst = QFormLayout(g_inst)
        self.inst_combo = QComboBox()
        for key, inst in INSTRUMENTS.items():
            self.inst_combo.addItem(inst.label, key)
        self.tuning_combo = QComboBox()
        self.custom_edit = QLineEdit()
        self.custom_edit.setPlaceholderText("e.g. D2 A2 D3 G3 B3 E4  or  DADGBE")
        self.custom_edit.setToolTip("Notes from lowest to highest string. Octave numbers are optional.")
        self.capo_spin = QSpinBox()
        self.capo_spin.setRange(0, 12)
        self.capo_spin.setSpecialValueText("none")
        f_inst.addRow("Type", self.inst_combo)
        f_inst.addRow("Tuning", self.tuning_combo)
        f_inst.addRow("Custom", self.custom_edit)
        self.capo_label = QLabel("Capo")
        f_inst.addRow(self.capo_label, self.capo_spin)
        side_l.addWidget(g_inst)

        g_an = QGroupBox("Analysis")
        f_an = QFormLayout(g_an)
        self.sep_check = QCheckBox("Separate instrument from mix")
        self.sep_check.setToolTip("Uses Demucs to isolate the bass or guitar from a full band recording.\n"
                                  "Untick for recordings of a solo instrument (faster).")
        self.method_combo = QComboBox()
        self.method_combo.addItem("pYIN (monophonic, best for bass lines)", "pyin")
        self.method_combo.addItem("basic-pitch (polyphonic)", "basic-pitch")
        self.method_label = QLabel("Bass detection")
        self.device_info = QLabel("Device: detecting…")
        self.device_info.setStyleSheet("color: gray")
        self.analyze_btn = QPushButton("Analyze")
        self.analyze_btn.setDefault(True)
        self.analyze_btn.setMinimumHeight(34)
        self.analyze_btn.clicked.connect(self.start_analysis)
        f_an.addRow(self.sep_check)
        f_an.addRow(self.method_label, self.method_combo)
        f_an.addRow(self.device_info)
        f_an.addRow(self.analyze_btn)
        side_l.addWidget(g_an)

        g_r = QGroupBox("Rhythm")
        f_r = QFormLayout(g_r)
        bpm_row = QHBoxLayout()
        self.bpm_check = QCheckBox("Override")
        self.bpm_spin = QDoubleSpinBox()
        self.bpm_spin.setRange(30, 300)
        self.bpm_spin.setDecimals(1)
        self.bpm_spin.setValue(120)
        self.bpm_spin.setSuffix(" BPM")
        bpm_row.addWidget(self.bpm_check)
        bpm_row.addWidget(self.bpm_spin)
        self.detected_bpm = QLabel("Detected: –")
        self.timesig_combo = QComboBox()
        self.timesig_combo.addItems(TIME_SIGS)
        self.timesig_combo.setEditable(True)
        self.grid_combo = QComboBox()
        self.grid_combo.addItem("1/16 notes", 4)
        self.grid_combo.addItem("1/8 notes", 2)
        f_r.addRow("Tempo", bpm_row)
        f_r.addRow("", self.detected_bpm)
        f_r.addRow("Time signature", self.timesig_combo)
        f_r.addRow("Quantize to", self.grid_combo)
        side_l.addWidget(g_r)

        g_d = QGroupBox("Tab")
        f_d = QFormLayout(g_d)
        conf_row = QHBoxLayout()
        self.conf_slider = QSlider(Qt.Orientation.Horizontal)
        self.conf_slider.setRange(0, 95)
        self.conf_slider.setValue(30)
        self.conf_value = QLabel("0.30")
        self.conf_slider.setToolTip("Notes the detector is less sure about than this are hidden.")
        conf_row.addWidget(self.conf_slider)
        conf_row.addWidget(self.conf_value)
        self.tech_check = QCheckBox("Show h / p / slide marks")
        self.notes_info = QLabel("")
        self.notes_info.setStyleSheet("color: gray")
        f_d.addRow("Min. confidence", conf_row)
        f_d.addRow(self.tech_check)
        f_d.addRow(self.notes_info)
        side_l.addWidget(g_d)
        side_l.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(side)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumWidth(320)
        split.addWidget(scroll)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 8, 8, 8)
        # honesty banner (dismissable, remembered)
        self.banner = QFrame()
        self.banner.setStyleSheet("QFrame { background: #fff4d6; border: 1px solid #e9c46a; border-radius: 4px; }"
                                  "QLabel { color: #5a4300; border: none; }")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(8, 4, 4, 4)
        msg = QLabel("ℹ " + DISCLAIMER + " Click any fret number to fix or delete it.")
        msg.setWordWrap(True)
        close = QToolButton()
        close.setText("✕")
        close.setAutoRaise(True)
        close.setToolTip("Hide this note")
        close.clicked.connect(self._hide_banner)
        bl.addWidget(msg, 1)
        bl.addWidget(close)
        rl.addWidget(self.banner)

        play_row = QHBoxLayout()
        self.play_source = QComboBox()
        self.play_source.addItem("Original audio", "mix")
        self.play_source.addItem("Isolated stem", "stem")
        self.play_source.addItem("Detected notes (synth preview)", "preview")
        self.play_btn = QPushButton("▶ Play")
        self.play_btn.clicked.connect(self.toggle_play)
        self.follow_check = QCheckBox("Cursor follows playback")
        self.follow_check.setChecked(True)
        play_row.addWidget(QLabel("Listen:"))
        play_row.addWidget(self.play_source)
        play_row.addWidget(self.play_btn)
        play_row.addWidget(self.follow_check)
        play_row.addStretch(1)
        self.export_btn = QPushButton("Export…")
        self.export_btn.clicked.connect(self.export_dialog)
        play_row.addWidget(self.export_btn)
        rl.addLayout(play_row)

        self.view = TabView()
        self.view.noteClicked.connect(self.edit_note)
        rl.addWidget(self.view, 1)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([340, 860])

        sb = self.statusBar()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.setRange(0, 1000)
        self.progress.hide()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.cancel_analysis)
        self.cancel_btn.hide()
        sb.addPermanentWidget(self.progress)
        sb.addPermanentWidget(self.cancel_btn)
        mode = "portable mode" if self.paths.portable else "installed mode"
        sb.showMessage(f"Ready ({mode}).")

        # signals that only need a re-layout of the tab
        self.inst_combo.currentIndexChanged.connect(self._on_instrument_changed)
        self.tuning_combo.currentIndexChanged.connect(self._on_tuning_changed)
        self.custom_edit.editingFinished.connect(self._on_tuning_changed)
        for w in (self.capo_spin, self.bpm_spin):
            w.valueChanged.connect(self._schedule_rebuild_clear)
        self.bpm_check.toggled.connect(self._schedule_rebuild_clear)
        self.timesig_combo.currentTextChanged.connect(self._schedule_rebuild_clear)
        self.grid_combo.currentIndexChanged.connect(self._schedule_rebuild_clear)
        self.conf_slider.valueChanged.connect(self._on_conf)
        self.tech_check.toggled.connect(self._schedule_rebuild)
        self.sep_check.toggled.connect(self._update_enabled)
        self.method_combo.currentIndexChanged.connect(self._update_enabled)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        fm = mb.addMenu("&File")
        a = QAction("&Open audio…", self, shortcut=QKeySequence.StandardKey.Open, triggered=self.open_dialog)
        fm.addAction(a)
        self.analyze_act = QAction("&Analyze", self, shortcut="Ctrl+R", triggered=self.start_analysis)
        fm.addAction(self.analyze_act)
        fm.addSeparator()
        self.export_menu = fm.addMenu("&Export")
        for ext, label in EXPORT_FORMATS.items():
            self.export_menu.addAction(QAction(label, self, triggered=lambda _=False, e=ext: self.export_dialog(e)))
        fm.addSeparator()
        fm.addAction(QAction("&Quit", self, shortcut=QKeySequence.StandardKey.Quit, triggered=self.close))
        mm = mb.addMenu("&Models")
        mm.addAction(QAction("Model status…", self, triggered=self.show_models))
        mm.addAction(QAction("Download Demucs separation model…", self, triggered=self.download_demucs))
        hm = mb.addMenu("&Help")
        hm.addAction(QAction("Show tips banner", self, triggered=self._show_banner))
        hm.addAction(QAction("Open data / log folder", self, triggered=self._open_data_folder))
        hm.addAction(QAction("&About TabForge", self, triggered=self.show_about))

    # ================================================================== settings
    def _load_settings(self) -> None:
        s = self.settings
        inst = s.get("analysis/instrument", "guitar")
        idx = self.inst_combo.findData(inst)
        self.inst_combo.blockSignals(True)
        self.inst_combo.setCurrentIndex(max(idx, 0))
        self.inst_combo.blockSignals(False)
        self._fill_tunings()
        self.sep_check.setChecked(s.get("analysis/separate", True, bool))
        self.method_combo.setCurrentIndex(max(0, self.method_combo.findData(s.get("analysis/bass_method", "pyin"))))
        self.capo_spin.setValue(s.get("tab/capo", 0, int))
        self.tech_check.setChecked(s.get("tab/techniques", True, bool))
        self.conf_slider.setValue(int(s.get("tab/min_confidence", 30, int)))
        self.timesig_combo.setCurrentText(s.get("tab/time_sig", "4/4"))
        self.grid_combo.setCurrentIndex(max(0, self.grid_combo.findData(s.get("tab/grid", 4, int))))
        self.banner.setVisible(not s.get("ui/banner_hidden", False, bool))
        geo = s.get("ui/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self._on_conf(self.conf_slider.value())
        log.info("Settings: %s; last folder resolves to %s", self.paths.settings_file, self.settings.last_dir())

    def _save_settings(self) -> None:
        s = self.settings
        inst = self.instrument()
        s.set("analysis/instrument", inst)
        s.set("analysis/separate", self.sep_check.isChecked())
        s.set("analysis/bass_method", self.method_combo.currentData())
        s.set(f"tuning/{inst}", self.tuning_combo.currentText())
        s.set(f"tuning/{inst}_custom", self.custom_edit.text())
        s.set("tab/capo", self.capo_spin.value())
        s.set("tab/techniques", self.tech_check.isChecked())
        s.set("tab/min_confidence", self.conf_slider.value())
        s.set("tab/time_sig", self.timesig_combo.currentText())
        s.set("tab/grid", self.grid_combo.currentData())
        s.set("ui/geometry", self.saveGeometry())
        s.sync()

    # ================================================================== helpers
    def instrument(self) -> str:
        return self.inst_combo.currentData()

    def _fill_tunings(self) -> None:
        inst = self.instrument()
        self.tuning_combo.blockSignals(True)
        self.tuning_combo.clear()
        self.tuning_combo.addItems(list(PRESETS[inst]))
        self.tuning_combo.addItem(CUSTOM)
        saved = self.settings.get(f"tuning/{inst}", "")
        i = self.tuning_combo.findText(saved)
        self.tuning_combo.setCurrentIndex(max(i, 0))
        self.custom_edit.setText(self.settings.get(f"tuning/{inst}_custom", ""))
        self.tuning_combo.blockSignals(False)
        is_guitar = not INSTRUMENTS[inst].is_bass
        self.capo_spin.setVisible(is_guitar)
        self.capo_label.setVisible(is_guitar)
        self._update_enabled()

    def current_tuning(self):
        inst = self.instrument()
        if self.tuning_combo.currentText() == CUSTOM:
            text = self.custom_edit.text().strip()
            if not text:
                raise TuningError("Type the notes of each string for a custom tuning.")
            return get_tuning(inst, text)
        return get_tuning(inst, self.tuning_combo.currentText())

    def _time_sig(self) -> tuple[int, int]:
        try:
            a, b = (int(x) for x in self.timesig_combo.currentText().split("/"))
            if a < 1 or b not in (1, 2, 4, 8, 16):
                raise ValueError
            return a, b
        except ValueError:
            return 4, 4

    def _update_title(self) -> None:
        name = f" — {self.file_path.name}" if self.file_path else ""
        self.setWindowTitle(full_title() + name)

    def _update_enabled(self) -> None:
        busy = self._thread is not None
        is_bass = INSTRUMENTS[self.instrument()].is_bass
        self.method_combo.setVisible(is_bass)
        self.method_label.setVisible(is_bass)
        self.custom_edit.setEnabled(self.tuning_combo.currentText() == CUSTOM)
        self.analyze_btn.setEnabled(self.file_path is not None and not busy)
        self.analyze_act.setEnabled(self.file_path is not None and not busy)
        for w in (self.open_btn, self.inst_combo, self.sep_check, self.method_combo):
            w.setEnabled(not busy)
        has_tab = self.tab is not None
        self.export_btn.setEnabled(has_tab)
        self.export_menu.setEnabled(has_tab)
        self.play_btn.setEnabled(self.raw is not None and self.player.available)
        if self.raw is not None and self._analysis_key != self._current_analysis_key():
            self.analyze_btn.setText("Analyze again (settings changed)")
        else:
            self.analyze_btn.setText("Analyze")

    def _current_analysis_key(self):
        return (str(self.file_path), self.instrument(), self.sep_check.isChecked(),
                self.method_combo.currentData() if INSTRUMENTS[self.instrument()].is_bass else None)

    # ================================================================== file handling
    def open_dialog(self) -> None:
        opts = QFileDialog.Option(0)
        if self.paths.portable:  # native dialogs write "recent files" outside the USB folder
            opts |= QFileDialog.Option.DontUseNativeDialog
        path, _ = QFileDialog.getOpenFileName(self, "Open audio file", str(self.settings.last_dir()),
                                              "Audio (*.wav *.mp3 *.WAV *.MP3)", options=opts)
        if path:
            self.load_file(path)

    def load_file(self, path: str) -> bool:
        try:
            p = check_supported(path)
        except UnsupportedFileError as exc:
            QMessageBox.warning(self, "Unsupported file", str(exc))
            return False
        self.player.stop()
        self.file_path = p
        self.settings.set_last_dir(p.parent)
        self.file_label.setText(f"<b>{p.name}</b><br><span style='color:gray'>{p.parent}</span>")
        self.raw = None
        self.tab = None
        self.overrides.clear()
        self.view.set_result(None)
        self._update_title()
        self._update_enabled()
        self.statusBar().showMessage("File loaded. Check instrument and tuning, then press Analyze.")
        return True

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        urls = [u for u in e.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        path = urls[0].toLocalFile()
        if not path.lower().endswith(SUPPORTED_EXTENSIONS):
            QMessageBox.warning(self, "Unsupported file",
                                f"'{Path(path).name}' is not supported. TabForge accepts .wav and .mp3 files only.")
            return
        if self._thread is None:
            self.load_file(path)

    # ================================================================== analysis
    def start_analysis(self) -> None:
        if self.file_path is None or self._thread is not None:
            return
        try:
            tuning = self.current_tuning()
        except TuningError as exc:
            QMessageBox.warning(self, "Tuning", str(exc))
            return
        self.player.stop()
        opts = AnalysisOptions(self.instrument(), self.sep_check.isChecked(),
                               self.method_combo.currentData(), "auto", tuning)
        self._analysis_key = self._current_analysis_key()
        self._worker = AnalysisWorker(str(self.file_path), opts)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_analysis_done)
        self._worker.failed.connect(self._on_analysis_failed)
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_btn.show()
        self.cancel_btn.setEnabled(True)
        self._thread = start_in_thread(self._worker, self)
        self._update_enabled()
        self._save_settings()

    def cancel_analysis(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.statusBar().showMessage("Cancelling…")

    def _finish_thread(self) -> None:
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
            self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self.progress.hide()
        self.cancel_btn.hide()
        self._update_enabled()

    def _on_progress(self, frac: float, msg: str) -> None:
        self.progress.setValue(int(frac * 1000))
        self.statusBar().showMessage(msg)

    def _on_analysis_done(self, raw: RawAnalysis) -> None:
        self._finish_thread()
        self.raw = raw
        self.overrides.clear()
        self.preview_dirty = True
        self.detected_bpm.setText(f"Detected: {raw.bpm:g} BPM")
        if not self.bpm_check.isChecked():
            self.bpm_spin.blockSignals(True)
            self.bpm_spin.setValue(raw.bpm)
            self.bpm_spin.blockSignals(False)
        self.play_source.model().item(1).setEnabled(raw.separated)
        self.rebuild_tab()
        msg = f"Found {len(raw.notes)} notes ({raw.method}{', separated' if raw.separated else ''})."
        for w in raw.warnings:
            msg += " " + w
        self.statusBar().showMessage(msg, 15000)
        self._update_enabled()

    def _on_analysis_failed(self, msg: str, kind: str) -> None:
        self._finish_thread()
        if kind == "cancelled":
            self.statusBar().showMessage("Analysis cancelled.", 5000)
            return
        if kind == "model":
            box = QMessageBox(QMessageBox.Icon.Question, "Separation model missing", msg, parent=self)
            dl = box.addButton("Download (≈84 MB)", QMessageBox.ButtonRole.AcceptRole)
            skip = box.addButton("Analyze without separation", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is dl:
                self.download_demucs(then_analyze=True)
            elif box.clickedButton() is skip:
                self.sep_check.setChecked(False)
                self.start_analysis()
            return
        self.statusBar().showMessage("Analysis failed.", 5000)
        QMessageBox.critical(self, "Analysis failed", msg)

    # ================================================================== tab building
    def _on_conf(self, v: int) -> None:
        self.conf_value.setText(f"{v / 100:.2f}")
        self._schedule_rebuild()

    def _schedule_rebuild(self, *_):
        self.rebuild_timer.start()

    def _schedule_rebuild_clear(self, *_):
        """Changes that move notes in time or on the neck invalidate manual edits."""
        if self.overrides:
            self.overrides.clear()
            self.statusBar().showMessage("Manual note edits were reset because the grid or tuning changed.", 6000)
        self._schedule_rebuild()

    def _on_instrument_changed(self) -> None:
        self._fill_tunings()
        self.overrides.clear()
        self._update_enabled()
        if self.raw is not None and self.raw.instrument != self.instrument():
            self.statusBar().showMessage("Instrument changed: press Analyze again to re-detect notes.", 8000)

    def _on_tuning_changed(self) -> None:
        self._update_enabled()
        self._schedule_rebuild_clear()

    def tab_options(self) -> TabOptions:
        return TabOptions(self.current_tuning(), self.capo_spin.value() if not INSTRUMENTS[self.instrument()].is_bass
                          else 0, self.conf_slider.value() / 100,
                          self.bpm_spin.value() if self.bpm_check.isChecked() else None, self._time_sig(),
                          self.grid_combo.currentData(), self.tech_check.isChecked(), dict(self.overrides))

    def rebuild_tab(self) -> None:
        if self.raw is None:
            return
        if self.raw.instrument != self.instrument():
            return  # need a new analysis first
        try:
            opts = self.tab_options()
        except TuningError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        if len(opts.tuning.pitches) != INSTRUMENTS[self.instrument()].strings and \
                self.tuning_combo.currentText() != CUSTOM:
            return
        self.tab = build_tab(self.raw, opts)
        self.preview_dirty = True
        self._render()
        n = len(self.tab.notes)
        hidden = sum(1 for x in self.raw.notes if x.confidence < opts.min_confidence)
        info = f"{n} notes shown, {hidden} hidden by the confidence filter"
        if self.tab.dropped:
            info += f", {self.tab.dropped} not playable in this tuning"
        if self.overrides:
            info += f", {len(self.overrides)} edited"
        self.notes_info.setText(info)
        self._update_enabled()

    def _render(self) -> None:
        if self.tab is None:
            return
        self.view.set_result(render_ascii(self.tab, techniques=self.tech_check.isChecked(),
                                          width=self.view.chars_per_line()))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.tab is not None:
            self.rebuild_timer.start()

    # ================================================================== editing
    def edit_note(self, note_id: int) -> None:
        if self.tab is None:
            return
        note = self.tab.note_by_id(note_id)
        if note is None:
            return
        # overrides are keyed by the note's original (tick, detected pitch)
        key = next((k for k, v in self.overrides.items() if k[0] == note.start and v == (note.string, note.fret)),
                   (note.start, note.pitch))
        dlg = NoteEditDialog(self.tab, note, self)
        if dlg.exec():
            if dlg.action == dlg.DELETE:
                self.overrides[key] = None
            else:
                self.overrides[key] = dlg.chosen()
            self.rebuild_tab()
        self.view.clear_selection()

    # ================================================================== playback
    def toggle_play(self) -> None:
        if self.player.is_playing():
            self.player.stop()
            return
        if self.raw is None:
            return
        src = self.play_source.currentData()
        if src == "mix":
            path = self.raw.mix_path
        elif src == "stem":
            path = self.raw.stem_path if self.raw.separated else self.raw.mix_path
        else:
            path = self._ensure_preview()
        if not path or not Path(path).exists():
            QMessageBox.warning(self, "Playback", "The audio for playback is no longer available. Analyze again.")
            return
        self.player.play(path)

    def _ensure_preview(self) -> str | None:
        if self.tab is None:
            return None
        if self.preview_dirty or self.preview_path is None or not self.preview_path.exists():
            from ..core.synth import write_preview

            self.player.stop()
            self.preview_path = self.paths.temp_dir() / "preview.wav"
            write_preview(self.tab, self.preview_path, total_seconds=self.raw.duration if self.raw else None)
            self.preview_dirty = False
        return str(self.preview_path)

    def _on_play_position(self, seconds: float) -> None:
        if self.tab is None:
            return
        tick = int(float(self.tab.grid.time_to_tick(seconds)))
        self.view.set_cursor_tick(tick if tick >= 0 else None, follow=self.follow_check.isChecked())

    def _on_play_state(self, playing: bool) -> None:
        self.play_btn.setText("■ Stop" if playing else "▶ Play")
        if not playing:
            self.view.set_cursor_tick(None, follow=False)

    # ================================================================== export
    def export_dialog(self, ext: str | None = None) -> None:
        if self.tab is None:
            return
        base = self.file_path.stem if self.file_path else "tab"
        filters = ";;".join(EXPORT_FORMATS.values())
        chosen_filter = EXPORT_FORMATS.get(ext or ".txt")
        opts = QFileDialog.Option(0)
        if self.paths.portable:
            opts |= QFileDialog.Option.DontUseNativeDialog
        start = self.settings.paths.resolve_user_path(self.settings.get("paths/export_dir_rel", ""),
                                                      self.settings.get("paths/export_dir_abs", ""),
                                                      self.settings.last_dir())
        path, flt = QFileDialog.getSaveFileName(self, "Export tab", str(start / (base + (ext or ".txt"))),
                                                filters, chosen_filter, options=opts)
        if not path:
            return
        p = Path(path)
        if p.suffix.lower() not in (".txt", ".mid", ".midi", ".musicxml", ".xml", ".gp5"):
            ext_from_filter = next((e for e, lbl in EXPORT_FORMATS.items() if lbl == flt), ".txt")
            p = p.with_name(p.name + ext_from_filter)
        try:
            export(self.tab, p, techniques=self.tech_check.isChecked())
        except Exception as exc:  # noqa: BLE001
            log.exception("Export failed")
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        enc = self.paths.encode_user_path(p.parent)
        self.settings.set("paths/export_dir_abs", enc["abs"])
        self.settings.set("paths/export_dir_rel", enc["rel"])
        self.statusBar().showMessage(f"Exported {p}", 8000)

    # ================================================================== models / about
    def _on_warm(self, device: str) -> None:
        self.device_label = device
        self.device_info.setText(f"Device for separation: {device}")
        self._warm_thread.quit()

    def show_models(self) -> None:
        from ..core.model_store import status

        st = status()
        lines = [f"Demucs htdemucs: {st['demucs'] or 'NOT INSTALLED'}",
                 f"basic-pitch (ONNX): {st['basic_pitch'] or 'NOT FOUND'}",
                 "", "Search order:"] + [f"  {d}" for d in self.paths.model_search_dirs]
        QMessageBox.information(self, "Models", "\n".join(str(x) for x in lines))

    def download_demucs(self, then_analyze: bool = False) -> None:
        dlg = QProgressDialog("Downloading Demucs model (htdemucs, ≈84 MB)…", "Cancel", 0, 100, self)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        worker = DownloadWorker()
        thread = start_in_thread(worker, self)

        def prog(done: int, total: int) -> None:
            dlg.setValue(int(done * 100 / total) if total else 0)
            dlg.setLabelText(f"Downloading Demucs model… {done / 1e6:.1f} / {total / 1e6:.1f} MB")

        def finish(ok: bool, msg: str) -> None:
            thread.quit()
            thread.wait()
            dlg.close()
            if ok:
                self.statusBar().showMessage("Demucs model installed.", 6000)
                if then_analyze:
                    self.start_analysis()
            elif "cancel" not in msg.lower():
                QMessageBox.critical(self, "Download failed",
                                     msg + "\n\nYou can still analyze with separation turned off.")

        worker.progress.connect(prog)
        worker.finished.connect(lambda p: finish(True, p))
        worker.failed.connect(lambda m: finish(False, m))
        dlg.canceled.connect(worker.cancel)
        self._dl = (worker, thread)

    def show_about(self) -> None:
        import platform

        from ..core.model_store import status

        st = status()
        mode = (f"Portable mode — data folder:<br><code>{self.paths.data_dir}</code>" if self.paths.portable
                else f"Installed mode — settings:<br><code>{self.paths.settings_file}</code>")
        QMessageBox.about(
            self, "About TabForge",
            f"<h3>{full_title()}</h3>"
            f"<p>Turns .wav and .mp3 recordings into guitar and bass tablature.</p>"
            f"<p>{mode}<br>Logs: <code>{self.paths.log_dir}</code></p>"
            f"<p>Separation model: {'installed' if st['demucs'] else 'missing'} · "
            f"Device: {self.device_label}<br>Python {platform.python_version()} · {platform.system()} "
            f"{platform.release()}</p>"
            f"<p><i>{DISCLAIMER}</i></p>"
            "<p>Built with Demucs (Meta, MIT), basic-pitch (Spotify, Apache-2.0), librosa (ISC), "
            "Qt/PySide6 (LGPL), FFmpeg (LGPL), PyGuitarPro (LGPL).</p>")

    def _hide_banner(self) -> None:
        self.banner.hide()
        self.settings.set("ui/banner_hidden", True)

    def _show_banner(self) -> None:
        self.banner.show()
        self.settings.set("ui/banner_hidden", False)

    def _open_data_folder(self) -> None:
        folder = self.paths.data_dir if self.paths.portable else self.paths.log_dir
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ================================================================== shutdown
    def closeEvent(self, e) -> None:
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(8000)
        if self._warm_thread.isRunning():
            self._warm_thread.quit()
            self._warm_thread.wait(3000)
        self.player.stop()
        self._save_settings()
        self.paths.cleanup_temp()
        super().closeEvent(e)
