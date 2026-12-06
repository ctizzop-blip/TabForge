"""PyInstaller entry point for the console executable (tabforge-cli / tabforge-cli.exe)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from tabforge.cli import main

    sys.exit(main())
