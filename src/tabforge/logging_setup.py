"""File logging into the platform (or portable) log folder."""

from __future__ import annotations

import logging
import logging.handlers
import sys

from .paths import AppPaths

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(paths: AppPaths, level: int = logging.INFO, console: bool = False) -> logging.Logger:
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        if getattr(h, "_tabforge", False):
            root.removeHandler(h)
    try:
        paths.log_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            paths.log_dir / "tabforge.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(logging.Formatter(LOG_FORMAT))
        fh._tabforge = True  # type: ignore[attr-defined]
        root.addHandler(fh)
    except OSError as exc:  # read-only drive: keep running without a log file
        print(f"TabForge: cannot write log file: {exc}", file=sys.stderr)
    if console and sys.stderr is not None:
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        sh.setLevel(logging.WARNING)
        sh._tabforge = True  # type: ignore[attr-defined]
        root.addHandler(sh)
    for noisy in ("numba", "matplotlib", "urllib3", "PIL", "basic_pitch"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    log = logging.getLogger("tabforge")
    log.info("Logging to %s (portable=%s)", paths.log_dir, paths.portable)
    return log
