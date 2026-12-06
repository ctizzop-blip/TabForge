"""Filesystem locations, including automatic portable (USB) mode.

Portable mode is enabled when any of these holds:

* ``--portable-root DIR`` was passed, or ``TABFORGE_PORTABLE_ROOT`` is set
  (the Linux USB launcher uses this when it has to run a host copy of the
  AppImage);
* the app is frozen and a ``data/`` folder or a ``portable.flag`` file sits
  next to the executable (for an AppImage: next to the ``.AppImage`` file).

In portable mode every setting, log, cache and downloaded model lives in
``<root>/data`` and ``<root>/models``. Scratch audio goes to the host's system
temp folder, never to the drive. Nothing is written to the registry, %APPDATA%,
~/.config or ~/.cache.

This module must not import Qt or any heavy library: it runs before them.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR_NAME = "TabForge"
ENV_PORTABLE_ROOT = "TABFORGE_PORTABLE_ROOT"
ENV_MODELS_DIR = "TABFORGE_MODELS_DIR"
TEMP_PREFIX = "tabforge-"
TEMP_MARKER = ".tabforge-temp"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Directory holding bundled read-only resources."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def source_repo_root() -> Path | None:
    """Repository root when running from a source checkout (src layout)."""
    if is_frozen():
        return None
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").exists() else None


def executable_dir() -> Path:
    """Folder the user launched from: the AppImage's folder, or the exe's folder."""
    appimage = os.environ.get("APPIMAGE")
    if appimage and Path(appimage).is_file():
        return Path(appimage).resolve().parent
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(sys.argv[0]).resolve().parent if sys.argv and sys.argv[0] else Path.cwd()


def _platform_dirs() -> tuple[Path, Path, Path, Path]:
    """(config, state/logs, cache, data) for an installed (non-portable) app."""
    home = Path.home()
    if sys.platform.startswith("win"):
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return (roaming / APP_DIR_NAME, local / APP_DIR_NAME, local / APP_DIR_NAME / "cache",
                local / APP_DIR_NAME)
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support" / APP_DIR_NAME
        return base, home / "Library" / "Logs" / APP_DIR_NAME, home / "Library" / "Caches" / APP_DIR_NAME, base
    name = APP_DIR_NAME.lower()
    xdg = lambda var, default: Path(os.environ.get(var) or default)  # noqa: E731
    return (xdg("XDG_CONFIG_HOME", home / ".config") / name,
            xdg("XDG_STATE_HOME", home / ".local" / "state") / name,
            xdg("XDG_CACHE_HOME", home / ".cache") / name,
            xdg("XDG_DATA_HOME", home / ".local" / "share") / name)


@dataclass
class AppPaths:
    portable: bool
    root: Path | None
    config_dir: Path
    log_dir: Path
    cache_dir: Path
    user_models_dir: Path
    model_search_dirs: list[Path] = field(default_factory=list)
    _temp_dir: Path | None = None

    @property
    def settings_file(self) -> Path:
        return self.config_dir / "settings.ini"

    @property
    def data_dir(self) -> Path:
        return self.config_dir

    def ensure(self) -> None:
        for d in (self.config_dir, self.log_dir, self.cache_dir):
            d.mkdir(parents=True, exist_ok=True)

    def temp_dir(self) -> Path:
        """Per-session scratch folder in the HOST system temp, removed at exit."""
        if self._temp_dir is None or not self._temp_dir.exists():
            d = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=tempfile.gettempdir()))
            (d / TEMP_MARKER).write_text(str(os.getpid()))
            self._temp_dir = d
            atexit.register(self.cleanup_temp)
        return self._temp_dir

    def cleanup_temp(self) -> None:
        if self._temp_dir is not None:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            self._temp_dir = None

    def find_model(self, relative: str) -> Path | None:
        for d in self.model_search_dirs:
            p = d / relative
            if p.exists():
                return p
        return None

    # -- user paths that should survive a changed drive letter / mount point ---
    def encode_user_path(self, path: str | os.PathLike) -> dict[str, str]:
        """Store a folder both absolute and, when on the portable drive, relative."""
        p = Path(path).resolve()
        out = {"abs": str(p), "rel": ""}
        if self.portable and self.root is not None:
            try:
                if p.anchor.lower() == self.root.resolve().anchor.lower():
                    out["rel"] = os.path.relpath(p, self.root.resolve())
            except ValueError:  # different drives on Windows
                pass
        return out

    def resolve_user_path(self, rel: str | None, abs_: str | None, fallback: Path | None = None) -> Path:
        candidates: list[Path] = []
        if self.portable and self.root is not None and rel:
            candidates.append((self.root / rel).resolve())
        if abs_:
            candidates.append(Path(abs_))
        for c in candidates:
            try:
                if c.is_dir():
                    return c
            except OSError:
                pass
        if fallback is not None and fallback.is_dir():
            return fallback
        if self.portable and self.root is not None:
            return self.root
        return Path.home()


def clean_stale_temp(max_age_s: float = 24 * 3600) -> None:
    """Remove scratch folders left behind by a crashed earlier session."""
    tmp = Path(tempfile.gettempdir())
    now = time.time()
    try:
        entries = list(tmp.glob(TEMP_PREFIX + "*"))
    except OSError:
        return
    for d in entries:
        try:
            if d.is_dir() and (d / TEMP_MARKER).exists() and now - d.stat().st_mtime > max_age_s:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def detect_portable_root(cli_root: str | None = None) -> Path | None:
    explicit = cli_root or os.environ.get(ENV_PORTABLE_ROOT)
    if explicit:
        return Path(explicit).expanduser().resolve()
    if is_frozen() or os.environ.get("APPIMAGE"):
        d = executable_dir()
        if (d / "data").is_dir() or (d / "portable.flag").exists():
            return d
    return None


def build_paths(portable_root: Path | None) -> AppPaths:
    search: list[Path] = []
    env_models = os.environ.get(ENV_MODELS_DIR)
    if env_models:
        search.append(Path(env_models))
    if portable_root is not None:
        data = portable_root / "data"
        paths = AppPaths(True, portable_root, data, data / "logs", data / "cache", portable_root / "models")
        search.append(portable_root / "models")
    else:
        cfg, state, cache, data = _platform_dirs()
        paths = AppPaths(False, None, cfg, state / "logs", cache, data / "models")
    if is_frozen():
        search.append(Path(sys.executable).resolve().parent / "models")
    search.append(bundle_dir() / "models")
    repo = source_repo_root()
    if repo is not None:
        search.append(repo / "models")
    search.append(paths.user_models_dir)
    seen: set[str] = set()
    paths.model_search_dirs = [p for p in search if not (str(p) in seen or seen.add(str(p)))]
    return paths


def apply_environment(paths: AppPaths) -> None:
    """Point third-party caches at our folders. Call before importing torch/numba/Qt."""
    numba_cache = paths.cache_dir / "numba"
    os.environ.setdefault("NUMBA_CACHE_DIR", str(numba_cache))
    os.environ.setdefault("TORCH_HOME", str(paths.cache_dir / "torch"))
    os.environ.setdefault("HF_HOME", str(paths.cache_dir / "huggingface"))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("MPLCONFIGDIR", str(paths.cache_dir / "matplotlib"))
    os.environ.setdefault("JOBLIB_MULTIPROCESSING", "0")  # avoids /dev/shm probing (no benefit for us)
    if paths.portable and sys.platform.startswith("linux"):
        # Fontconfig, Mesa shader caches, GTK etc. honour XDG_*; keep them off ~.
        tmp = Path(tempfile.gettempdir()) / f"tabforge-xdg-{os.getuid()}"
        for var, sub in (("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data"),
                         ("XDG_STATE_HOME", "state"), ("XDG_CONFIG_HOME", "config")):
            target = tmp / sub
            target.mkdir(parents=True, exist_ok=True)
            os.environ[var] = str(target)


_PATHS: AppPaths | None = None


def init_paths(portable_root: str | None = None, *, apply_env: bool = True) -> AppPaths:
    global _PATHS
    _PATHS = build_paths(detect_portable_root(portable_root))
    _PATHS.ensure()
    if apply_env:
        apply_environment(_PATHS)
    clean_stale_temp()
    return _PATHS


def get_paths() -> AppPaths:
    global _PATHS
    if _PATHS is None:
        _PATHS = build_paths(detect_portable_root())
        _PATHS.ensure()
    return _PATHS
