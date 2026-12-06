"""GUI entry point: portable-mode detection, logging, splash screen, main window."""

from __future__ import annotations

import argparse
import logging
import os
import sys


def _parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="TabForge", add_help=True)
    ap.add_argument("file", nargs="?", help="audio file to open")
    ap.add_argument("--portable-root", help="use this folder's data/ and models/ (portable mode)")
    ap.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)  # start, then quit
    args, _unknown = ap.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)

    # 1) paths + environment BEFORE Qt / numba / torch are imported
    from ..paths import init_paths

    paths = init_paths(args.portable_root)
    from ..logging_setup import setup_logging

    log = setup_logging(paths)
    from ..edition import edition_tag, full_title

    log.info("Starting %s (frozen=%s, portable=%s, root=%s)", full_title(), getattr(sys, "frozen", False),
             paths.portable, paths.root)

    from PySide6.QtCore import QCoreApplication, Qt, QTimer
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QSplashScreen

    QCoreApplication.setOrganizationName("TabForge")
    QCoreApplication.setApplicationName("TabForge")
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationDisplayName("TabForge")
    if sys.platform.startswith("linux"):
        app.setDesktopFileName("tabforge")

    from ..paths import bundle_dir

    res = bundle_dir() / "gui" / "resources"
    if not res.exists():
        res = os.path.join(os.path.dirname(__file__), "resources")
    tag = edition_tag().lower()
    icon_file = os.path.join(str(res), f"tabforge-{tag}.png")
    if not os.path.exists(icon_file):
        icon_file = os.path.join(str(res), "tabforge.png")
    icon = QIcon(icon_file)
    app.setWindowIcon(icon)

    # 2) splash while the (possibly slow, USB-hosted) libraries load
    pm = QPixmap(460, 260)
    pm.fill(QColor(28, 36, 66))
    p = QPainter(pm)
    p.drawPixmap(24, 62, QPixmap(icon_file).scaled(136, 136, Qt.AspectRatioMode.KeepAspectRatio,
                                                    Qt.TransformationMode.SmoothTransformation))
    p.setPen(QColor(235, 240, 250))
    f = QFont()
    f.setPointSize(20)
    f.setBold(True)
    p.setFont(f)
    p.drawText(180, 110, "TabForge")
    f.setPointSize(10)
    f.setBold(False)
    p.setFont(f)
    title = full_title().split("—", 1)
    p.drawText(182, 136, title[0].replace("TabForge ", "Version "))
    p.drawText(182, 156, title[1].strip() if len(title) > 1 else "")
    if paths.portable:
        p.setPen(QColor(150, 210, 120))
        p.drawText(182, 180, "Portable mode")
    p.end()
    splash = QSplashScreen(pm)
    splash.show()
    splash.showMessage("Loading audio engine…", Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
                       QColor(200, 210, 230))
    app.processEvents()

    from .main_window import MainWindow

    splash.showMessage("Opening window…", Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
                       QColor(200, 210, 230))
    app.processEvents()
    win = MainWindow(paths, icon)
    win.show()
    splash.finish(win)
    if args.file:
        win.load_file(args.file)
    app.aboutToQuit.connect(paths.cleanup_temp)
    if args.smoke_test:
        # Automated check used by the packaging tests: open, optionally analyse a file, then quit.
        def _poll() -> None:
            if win._thread is None:
                log.info("Smoke test done: %s notes", len(win.tab.notes) if win.tab else 0)
                win.close()
            else:
                QTimer.singleShot(250, _poll)

        if args.file:
            QTimer.singleShot(500, lambda: (win.start_analysis(), QTimer.singleShot(500, _poll)))
        else:
            QTimer.singleShot(1500, win.close)
    try:
        return app.exec()
    finally:
        logging.getLogger("tabforge").info("Exit")
        paths.cleanup_temp()
