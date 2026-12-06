"""Background workers (QThread) so the UI never blocks."""

from __future__ import annotations

import logging
import traceback

from PySide6.QtCore import QObject, QThread, Signal

from ..core.errors import CancelledError, ModelMissingError, TabForgeError
from ..core.pipeline import AnalysisOptions, CancelToken, analyze

log = logging.getLogger(__name__)


class AnalysisWorker(QObject):
    progress = Signal(float, str)
    finished = Signal(object)  # RawAnalysis
    failed = Signal(str, str)  # message, kind ("error", "model", "cancelled")

    def __init__(self, path: str, opts: AnalysisOptions) -> None:
        super().__init__()
        self.path = path
        self.opts = opts
        self.token = CancelToken()

    def cancel(self) -> None:
        self.token.cancel()

    def run(self) -> None:
        try:
            raw = analyze(self.path, self.opts, lambda f, m: self.progress.emit(f, m), self.token)
        except CancelledError:
            self.failed.emit("Analysis cancelled.", "cancelled")
        except ModelMissingError as exc:
            self.failed.emit(str(exc), "model")
        except TabForgeError as exc:
            log.warning("Analysis failed: %s", exc)
            self.failed.emit(str(exc), "error")
        except MemoryError:
            self.failed.emit("Ran out of memory. Try a shorter file or turn off source separation.", "error")
        except Exception as exc:  # noqa: BLE001
            log.error("Unexpected analysis error\n%s", traceback.format_exc())
            self.failed.emit(f"Unexpected error: {exc}\n\nDetails are in the log file.", "error")
        else:
            self.finished.emit(raw)


class DownloadWorker(QObject):
    progress = Signal(int, int)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        from ..core.model_store import download_demucs

        try:
            p = download_demucs(lambda d, t: self.progress.emit(d, t), lambda: self._cancel)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        else:
            self.finished.emit(str(p))


class WarmupWorker(QObject):
    """Import heavy libraries in the background after the window appears."""

    done = Signal(str)

    def run(self) -> None:
        device = "CPU"
        try:
            import librosa  # noqa: F401
            import torch

            if torch.cuda.is_available():
                device = f"GPU ({torch.cuda.get_device_name(0)})"
        except Exception as exc:  # noqa: BLE001
            log.warning("Warm-up import failed: %s", exc)
        self.done.emit(device)


def start_in_thread(worker: QObject, parent: QObject) -> QThread:
    thread = QThread(parent)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    thread.start()
    return thread
