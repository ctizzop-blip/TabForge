"""Model availability checks and an optional downloader (used only if models are missing).

Release builds ship both models, so this is a fallback for source checkouts
or a damaged install. Downloads go to the user (or portable) models folder.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import urllib.request
from pathlib import Path
from typing import Callable

from ..paths import get_paths
from . import separation
from .errors import CancelledError, TabForgeError

log = logging.getLogger(__name__)


def status() -> dict[str, Path | None]:
    from .transcribe import basic_pitch_model_path

    try:
        bp = basic_pitch_model_path()
    except Exception:  # noqa: BLE001
        bp = None
    return {"demucs": separation.demucs_repo_dir(), "basic_pitch": bp}


def download_demucs(progress: Callable[[int, int], None] | None = None,
                    cancel: Callable[[], bool] | None = None, dest_dir: Path | None = None) -> Path:
    dest_dir = dest_dir or (get_paths().user_models_dir / "demucs")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / separation.DEMUCS_SIG_FILE
    tmp = dest.with_suffix(".part")
    h = hashlib.sha256()
    log.info("Downloading %s -> %s", separation.DEMUCS_URL, dest)
    try:
        with urllib.request.urlopen(separation.DEMUCS_URL, timeout=30) as resp, open(tmp, "wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancel and cancel():
                    raise CancelledError("Download cancelled")
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except CancelledError:
        tmp.unlink(missing_ok=True)
        raise
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise TabForgeError(f"Download failed: {exc}") from exc
    if h.hexdigest() != separation.DEMUCS_SHA256:
        tmp.unlink(missing_ok=True)
        raise TabForgeError("Downloaded model is corrupt (checksum mismatch).")
    shutil.move(str(tmp), dest)
    (dest_dir / f"{separation.DEMUCS_MODEL_NAME}.yaml").write_text(separation.DEMUCS_YAML)
    return dest
