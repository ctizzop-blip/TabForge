"""Platform edition labels shown in window titles, About dialog and file names."""

from __future__ import annotations

import sys

from . import APP_NAME, __version__


def edition_name(platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform.startswith("win"):
        return "Windows 11 Edition"
    if platform.startswith("linux"):
        return "Linux Mint Edition"
    if platform == "darwin":
        return "macOS (source) Edition"
    return "Source Edition"


def edition_tag(platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform.startswith("win"):
        return "WIN"
    if platform.startswith("linux"):
        return "LINUX"
    return "SRC"


def full_title(platform: str | None = None) -> str:
    """e.g. 'TabForge 1.0.0 — Linux Mint Edition'."""
    return f"{APP_NAME} {__version__} — {edition_name(platform)}"
