"""Audio playback (original mix, isolated stem or synthesized preview) via QtMultimedia."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal

log = logging.getLogger(__name__)


class Player(QObject):
    positionChanged = Signal(float)  # seconds
    stateChanged = Signal(bool)  # playing?
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._player = None
        self._audio = None
        self.available = True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            self._player = QMediaPlayer(self)
            self._audio = QAudioOutput(self)
            self._audio.setVolume(0.9)
            self._player.setAudioOutput(self._audio)
            self._player.positionChanged.connect(lambda ms: self.positionChanged.emit(ms / 1000.0))
            self._player.playbackStateChanged.connect(
                lambda st: self.stateChanged.emit(st == QMediaPlayer.PlaybackState.PlayingState))
            self._player.errorOccurred.connect(lambda _e, msg: msg and self.error.emit(msg))
        except Exception as exc:  # noqa: BLE001
            log.warning("Audio playback unavailable: %s", exc)
            self.available = False

    def play(self, path: str | Path, start_s: float = 0.0) -> None:
        if not self.available:
            self.error.emit("Audio playback is not available on this system.")
            return
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        if start_s > 0:
            self._player.setPosition(int(start_s * 1000))
        self._player.play()

    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())  # release the file (Windows locks open files)

    def is_playing(self) -> bool:
        if self._player is None:
            return False
        from PySide6.QtMultimedia import QMediaPlayer

        return self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
