# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for TabForge (onedir, NOT onefile).

Produces dist/TabForge/ with
    TabForge(.exe)       GUI, windowed
    tabforge-cli(.exe)   console CLI, same engine
    _internal/           Python, Qt, libraries, ffmpeg/ffmpeg(.exe)
Model weights are NOT inside the bundle: the build scripts copy ./models next to
the executables (shared by the portable USB layout, the .deb, the AppImage and the
Windows installer).

Run from the repository root:  pyinstaller packaging/tabforge.spec --noconfirm
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from tabforge import __version__  # noqa: E402
from tabforge.edition import full_title  # noqa: E402

IS_WIN = sys.platform.startswith("win")
EDITION_ICON = ROOT / "packaging" / "icons" / ("tabforge-win.ico" if IS_WIN else "tabforge-linux-256.png")
FFMPEG = ROOT / "build" / "ffmpeg" / ("windows" if IS_WIN else "linux") / ("ffmpeg.exe" if IS_WIN else "ffmpeg")
if not FFMPEG.exists():
    raise SystemExit(f"ffmpeg not found at {FFMPEG}: run scripts/fetch_ffmpeg.py first")

datas = [
    (str(ROOT / "src" / "tabforge" / "gui" / "resources"), "gui/resources"),
    (str(FFMPEG.parent / "LICENSE.txt"), "ffmpeg"),
]
datas += collect_data_files("librosa")  # includes the lazy_loader .pyi stubs
datas += collect_data_files("resampy")  # resampling filter tables
datas += collect_data_files("demucs", includes=["remote/*"])
datas += collect_data_files("guitarpro")
binaries = [(str(FFMPEG), "ffmpeg")]

hiddenimports = (
    collect_submodules("tabforge")
    + collect_submodules("basic_pitch", filter=lambda n: n in (
        "basic_pitch", "basic_pitch.constants", "basic_pitch.note_creation"))
    + collect_submodules("demucs", filter=lambda n: not n.split(".")[-1] in (
        "train", "solver", "evaluate", "grids", "distrib", "svd", "augment", "ema"))
    + ["soxr", "PySide6.QtMultimedia"]
)

excludes = [
    "tkinter", "matplotlib", "IPython", "jupyter", "notebook", "pytest", "tensorflow", "tflite_runtime",
    "coremltools", "torchvision", "torchaudio", "triton", "torch.utils.tensorboard",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick",
    "PySide6.QtQml", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf",
    "PySide6.QtDesigner", "PySide6.QtBluetooth", "PySide6.QtSql", "PySide6.QtTest",
    # installed as dependencies but never imported by TabForge's code paths (verified with an
    # instrumented run of separation + both transcribers + all exporters):
    "sklearn", "sphn", "huggingface_hub", "hf_xet", "lameenc", "PIL", "IPython",
]

# torch ships its own test suite, test binaries and C++ headers: ~170 MB we never use
_DROP_PREFIXES = ("torch/test/", "torch/bin/", "torch/include/", "torch/share/cmake/")
_DROP_FILES = ("libtorchbind_test", "libaoti_custom_ops", "libbackend_with_compiler", "libjitbackend_test")


def _keep(entry):
    dest = entry[0].replace("\\", "/")
    if "torch_shm_manager" in dest:  # torch refuses to import without it
        return True
    return not dest.startswith(_DROP_PREFIXES) and not any(x in dest for x in _DROP_FILES)


version_file = None
if IS_WIN:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                      VarFileInfo, VarStruct, VSVersionInfo)

    nums = tuple(int(x) for x in __version__.split(".")) + (0,)
    version_file = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "TabForge"),
                StringStruct("FileDescription", full_title("win32")),
                StringStruct("FileVersion", __version__),
                StringStruct("InternalName", "TabForge"),
                StringStruct("OriginalFilename", "TabForge.exe"),
                StringStruct("ProductName", full_title("win32")),
                StringStruct("ProductVersion", __version__),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

block_cipher = None

a = Analysis(
    [str(ROOT / "packaging" / "entry_gui.py"), str(ROOT / "packaging" / "entry_cli.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
    # numba only honours NUMBA_CACHE_DIR when the jitted function's .py file exists on disk;
    # otherwise it silently caches into ~/.cache/numba or %LOCALAPPDATA%\\numba, which would break
    # the portable-mode promise. So librosa (and resampy) ship as real source files.
    module_collection_mode={"librosa": "py", "resampy": "py"},
)
a.datas = [e for e in a.datas if _keep(e)]
a.binaries = [e for e in a.binaries if _keep(e)]
pyz = PYZ(a.pure)

gui_exe = EXE(
    pyz,
    [s for s in a.scripts if "entry_cli" not in s[0]],
    [],
    exclude_binaries=True,
    name="TabForge",
    console=False,
    icon=str(EDITION_ICON),
    version=version_file,
    upx=False,
)
cli_exe = EXE(
    pyz,
    [s for s in a.scripts if "entry_gui" not in s[0]],
    [],
    exclude_binaries=True,
    name="tabforge-cli",
    console=True,
    icon=str(EDITION_ICON),
    version=version_file,
    upx=False,
)
coll = COLLECT(gui_exe, cli_exe, a.binaries, a.datas, strip=False, upx=False, name="TabForge")
