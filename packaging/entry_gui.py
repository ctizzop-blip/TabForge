"""PyInstaller entry point for the windowed GUI executable (TabForge / TabForge.exe)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from tabforge.__main__ import main

    sys.exit(main())
