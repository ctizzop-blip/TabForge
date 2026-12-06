"""Settings persisted with QSettings in INI format (never the Windows registry).

Installed: <platform config dir>/settings.ini. Portable: <USB folder>/data/settings.ini.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings

from ..paths import AppPaths


class Settings:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        paths.config_dir.mkdir(parents=True, exist_ok=True)
        self.qs = QSettings(str(paths.settings_file), QSettings.Format.IniFormat)

    def get(self, key: str, default: Any = None, type_: type | None = None) -> Any:
        if not self.qs.contains(key):
            return default
        val = self.qs.value(key)
        if type_ is bool:
            return val in (True, "true", "True", "1", 1)
        if type_ in (int, float):
            try:
                return type_(val)
            except (TypeError, ValueError):
                return default
        return val

    def set(self, key: str, value: Any) -> None:
        self.qs.setValue(key, value)

    def last_dir(self) -> Path:
        return self.paths.resolve_user_path(self.get("paths/last_dir_rel", ""), self.get("paths/last_dir_abs", ""))

    def set_last_dir(self, folder: str | Path) -> None:
        enc = self.paths.encode_user_path(folder)
        self.set("paths/last_dir_abs", enc["abs"])
        self.set("paths/last_dir_rel", enc["rel"])

    def sync(self) -> None:
        self.qs.sync()
