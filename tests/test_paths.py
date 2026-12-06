import os
import sys
from pathlib import Path

import pytest

from tabforge import paths as P


@pytest.fixture
def restore_env():
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


def test_not_portable_from_source(restore_env):
    os.environ.pop(P.ENV_PORTABLE_ROOT, None)
    os.environ.pop("APPIMAGE", None)
    assert P.detect_portable_root() is None


def test_portable_via_env(tmp_path, restore_env):
    os.environ[P.ENV_PORTABLE_ROOT] = str(tmp_path)
    root = P.detect_portable_root()
    assert root == tmp_path.resolve()
    ap = P.build_paths(root)
    assert ap.portable
    assert ap.settings_file == tmp_path.resolve() / "data" / "settings.ini"
    assert ap.log_dir == tmp_path.resolve() / "data" / "logs"
    assert ap.model_search_dirs[0] == tmp_path.resolve() / "models"


def test_portable_via_appimage_data_folder(tmp_path, restore_env, monkeypatch):
    os.environ.pop(P.ENV_PORTABLE_ROOT, None)
    app = tmp_path / "TabForge-LinuxMint-x86_64.AppImage"
    app.write_bytes(b"x")
    os.environ["APPIMAGE"] = str(app)
    assert P.detect_portable_root() is None  # no data/ folder yet
    (tmp_path / "data").mkdir()
    assert P.detect_portable_root() == tmp_path.resolve()
    (tmp_path / "data").rmdir()
    (tmp_path / "portable.flag").write_text("")
    assert P.detect_portable_root() == tmp_path.resolve()


def test_portable_via_frozen_exe(tmp_path, restore_env, monkeypatch):
    os.environ.pop(P.ENV_PORTABLE_ROOT, None)
    os.environ.pop("APPIMAGE", None)
    exe = tmp_path / "TabForge.exe"
    exe.write_bytes(b"x")
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert P.detect_portable_root() == tmp_path.resolve()


def test_installed_dirs_are_not_in_portable_root(tmp_path, restore_env):
    ap = P.build_paths(None)
    assert not ap.portable
    assert "TabForge".lower() in str(ap.config_dir).lower()


def test_relative_last_folder_survives_moved_drive(tmp_path, restore_env):
    drive1 = tmp_path / "media" / "usb1"
    root1 = drive1 / "TabForge-LinuxMint-v1.0.0"
    music1 = drive1 / "Music" / "Songs"
    music1.mkdir(parents=True)
    root1.mkdir(parents=True)
    enc = P.build_paths(root1).encode_user_path(music1)
    assert enc["rel"] == os.path.join("..", "Music", "Songs")
    # the drive is now mounted somewhere else
    drive2 = tmp_path / "run" / "media" / "me" / "STICK"
    drive2.parent.mkdir(parents=True)
    drive1.rename(drive2)
    ap2 = P.build_paths(drive2 / "TabForge-LinuxMint-v1.0.0")
    assert ap2.resolve_user_path(enc["rel"], enc["abs"]) == (drive2 / "Music" / "Songs").resolve()


def test_missing_last_folder_falls_back(tmp_path, restore_env):
    root = tmp_path / "usb"
    root.mkdir()
    ap = P.build_paths(root)
    assert ap.resolve_user_path("../gone", "/definitely/not/here") == root
    assert P.build_paths(None).resolve_user_path(None, "/definitely/not/here") == Path.home()


def test_temp_dir_is_in_system_temp_and_cleaned(tmp_path, restore_env):
    import tempfile

    ap = P.build_paths(tmp_path)
    d = ap.temp_dir()
    assert Path(tempfile.gettempdir()) in d.parents
    assert tmp_path not in d.parents
    (d / "stem.wav").write_bytes(b"0" * 10)
    ap.cleanup_temp()
    assert not d.exists()


def test_apply_environment_portable(tmp_path, restore_env):
    for v in ("NUMBA_CACHE_DIR", "TORCH_HOME", "HF_HOME", "XDG_CACHE_HOME"):
        os.environ.pop(v, None)
    ap = P.build_paths(tmp_path)
    P.apply_environment(ap)
    assert os.environ["NUMBA_CACHE_DIR"].startswith(str(tmp_path))
    assert os.environ["TORCH_HOME"].startswith(str(tmp_path))
    if sys.platform.startswith("linux"):
        assert "tabforge-xdg" in os.environ["XDG_CACHE_HOME"]
