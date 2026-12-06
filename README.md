# TabForge 1.0.0

TabForge turns a `.wav` or `.mp3` recording into guitar or bass tablature. You can view it as ASCII tab, correct it note by note, listen to a preview and export it to `.txt`, `.mid`, `.musicxml` or `.gp5` (Guitar Pro 5).

It ships as:
- **TabForge 1.0.0 — Windows 11 Edition:** an installer, plus a portable folder.
- **TabForge 1.0.0 — Linux Mint Edition:** a `.deb`, an AppImage, plus a portable folder.
- **A combined USB bundle:** both portable folders on one exFAT drive, with nothing installed on the host.

> Automatic transcription is a starting point, not a finished score. Check the result by ear. You can click any note in the tab to change its string or fret, or to delete it.

---

## Contents

1. [How it works](#how-it-works)
2. [Using the app](#using-the-app)
3. [Command line](#command-line)
4. [Running from source](#running-from-source)
5. [Tests](#tests)
6. [Building](#building)
7. [Portable USB mode](#portable-usb-mode)
8. [Models](#models)
9. [Deviations from the requested stack](#deviations-from-the-requested-stack)
10. [Known limitations](#known-limitations)
11. [Project layout](#project-layout)
12. [Third-party software](#third-party-software)

---

## How it works

```
load ──► separate ──► detect ──► quantize ──► fret ──► render / export
ffmpeg   Demucs        basic-pitch (guitar)   beat grid   Viterbi   ASCII, MIDI,
         htdemucs      pYIN + onsets (bass)   + BPM/TS    over       MusicXML, GP5
         (optional)    basic-pitch fallback   override    positions
```

- **Load.** Audio is decoded by the bundled ffmpeg (with soundfile + soxr as a fallback) to 44.1 kHz in the host's temp folder. Files are checked by extension *and* by content, and anything that isn't wav or mp3 is rejected with a clear message.
- **Separate.** Demucs `htdemucs` extracts the *other* stem (guitar) or the *bass* stem.
  - It processes 20-second chunks with cross-fades, so long files don't exhaust memory.
  - It uses CUDA when available, otherwise CPU. A checkbox skips it for solo recordings.
- **Detect.**
  - **Guitar:** basic-pitch's ONNX model runs directly through onnxruntime (no TensorFlow). Onset snapping, fragment merging and overtone suppression follow.
  - **Bass:** `librosa.pyin` runs in 30-second chunks and is segmented with onset detection. It also detects legato notes and glides. basic-pitch is available as an alternative.
- **Quantize.** librosa beat tracking estimates the BPM. Notes snap to a 1/16 or 1/8 grid. You can override BPM and time signature.
- **Fret.** A Viterbi search over every playable string/fret combination. It minimizes:
  - hand-position jumps (discounted after rests),
  - frets above 15,
  - stretches wider than 4 frets,
  - two notes on one string, which is forbidden.

  Open strings don't move the hand. If a chord is unplayable, its least confident note is dropped and reported.
- **Techniques.** Hammer-ons, pull-offs and slides are marked conservatively. They need a legato note (no new pluck) on the same string as the single note before it, both reasonably confident; hammer-ons and pull-offs need an interval of ≤5 frets, and slides need an audible glide. They can be switched off.

Analysis (steps 1–3) is the slow part and is cached. Changing tuning, capo, confidence, BPM, time signature or grid re-runs only steps 4–6, which is instant.

## Using the app

1. **Open a file** with *File → Open*, or drag it onto the window.
2. **Choose the instrument:** Guitar (6), Bass (4) or Bass (5).
3. **Choose the tuning:**
   - Guitar: Standard E, Drop D, E♭ Standard, D Standard, DADGAD, Open G.
   - Bass 4: EADG, Drop D.
   - Bass 5: BEADG.
   - **Custom**, entered low to high, e.g. `C2 G2 C3 F3 A3 D4` or `DGCFAD`.
4. **Set the capo** if there is one.
5. Leave **Separate instrument from mix** on for full mixes; turn it off for solo recordings.
6. **Analyze.** A progress bar, status text and a **Cancel** button appear in the status bar.
7. **Refine the result:**
   - The confidence slider hides doubtful notes.
   - Use the BPM / time-signature / grid controls if the beat grid is off.
   - Use the h/p/slide checkbox to show or hide technique marks.
8. **Edit:** click a note to set its string or fret (the dialog shows the pitch that results) or to delete it. Edits survive confidence and technique changes. They are cleared when the grid or tuning changes, because they no longer line up.
9. **Listen:** play the original mix, the separated stem, or a synthesized preview of the tab. With *Cursor follows playback* on, the tab highlights what is playing.
10. **Export** to `.txt`, `.mid`, `.musicxml` or `.gp5`.

Settings (last folder, instrument, tuning, options, window geometry) are remembered between sessions. Installed copies use the OS's normal settings location; the portable copy uses `data/settings.ini`. The log is `tabforge.log` in the app-data `logs` folder; *Help → Open data / log folder* opens it.

## Command line

```bash
tabforge song.mp3 --instrument bass --tuning EADG -o out.txt
```

```bash
tabforge riff.wav -i guitar -t "Drop D" --capo 2 -o riff.gp5 -o riff.musicxml
```

```bash
tabforge solo.wav --no-separation --bpm 96 --time-sig 6/8
```

Run `tabforge --help` for every option.
- The output format is chosen by the `-o` extension, and `-o` can be repeated.
- Without `-o`, the ASCII tab is printed.
- Exit codes: `0` ok, `1` analysis error, `2` bad input or options, `130` cancelled (Ctrl+C).

Where the CLI lives in each build:
- **Frozen builds:** `tabforge-cli` (`tabforge-cli.exe` on Windows) sits next to the GUI executable.
- **.deb:** installs both `tabforge` (GUI) and `tabforge-cli`.
- **AppImage:** `./TabForge-LinuxMint-x86_64.AppImage cli song.mp3 ...`

When `tabforge` is given CLI options it runs the CLI; given just a file, it opens the GUI.

## Running from source

You need **Python 3.11 exactly** (`requires-python = ">=3.11,<3.12"`; see [deviations](#deviations-from-the-requested-stack)).

1. Create and activate a virtual environment.

   Linux:
   ```bash
   python3.11 -m venv .venv
   ```
   ```bash
   source .venv/bin/activate
   ```
   Windows: `py -3.11 -m venv .venv`, then `.venv\Scripts\activate`.

2. Install the pinned dependencies (they include the CPU-only torch, from the PyTorch index).
   ```bash
   pip install -r requirements-dev.txt
   ```

3. basic-pitch is installed *without* its dependencies, so TensorFlow is never pulled in.
   ```bash
   pip install --no-deps -r requirements-nodeps.txt
   ```

4. Install TabForge itself.
   ```bash
   pip install --no-deps -e .
   ```

5. Fetch the models once (about 81 MB; verified by SHA-256). After this, everything runs offline.
   ```bash
   python scripts/fetch_models.py
   ```

6. Run the GUI.
   ```bash
   tabforge-gui
   ```
   Or the CLI:
   ```bash
   tabforge input.mp3 --instrument bass --tuning EADG -o out.txt
   ```

On Linux the Qt runtime needs a few system libraries, which desktop Mint already has. On a minimal system: `sudo apt install libegl1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0`.

Without ffmpeg on `PATH` (it is bundled in builds), wav works and mp3 is decoded through libsndfile.

**NVIDIA GPU:** install a CUDA build of torch, e.g. `pip install --force-reinstall --no-deps torch==2.15.0 --index-url https://download.pytorch.org/whl/cu128`. Demucs then uses CUDA automatically. The *Device for separation* label in the side panel shows which device is in use.

## Tests

To run the tests:
```bash
pytest
```

To skip the Demucs end-to-end tests:
```bash
pytest -m "not slow"
```

GUI tests on a headless machine:
```bash
QT_QPA_PLATFORM=offscreen pytest -m gui
```

The suite (107 tests) covers:
- **Units:** tuning parsing and presets, Viterbi fretting (playability, open position, jumps, high-fret avoidance, string clashes, capo, edited-note pinning), quantization, rendering, technique detection, exporters (re-read with mido, an XML parser and PyGuitarPro), portable-path logic and audio validation.
- **End to end:** synthesized plucked-string recordings (a bass line, a guitar melody with chords, mp3 input, a 3-minute file for chunking, and a mix through Demucs) go through the full pipeline. The tests check that the right pitches appear on sensible frets.

## Building

PyInstaller cannot cross-compile, so build each platform on that platform. Both builds are **onedir**, not onefile: startup is faster, and nothing is unpacked to temp on every launch.

### Linux (.deb + AppImage + portable folder)

Run this on Ubuntu 24.04 / Mint 22 (or older, never newer: the result needs the build host's glibc). You need `python3.11`, `python3.11-venv`, `dpkg-deb` and curl.
```bash
./build_linux.sh
```
Options:
- `--skip-deps` reuses `.venv-build`.
- `--cuda` bundles CUDA torch, which adds about 2.5 GB. That pushes the AppImage over the 4 GB FAT/exFAT-unfriendly range, so use it for the .deb only.

Outputs:

| File | Notes |
|---|---|
| `dist/tabforge_1.0.0_amd64.deb` | installs to `/opt/tabforge`, `/usr/bin/tabforge{,-cli}`, menu entry (*Sound & Video*), hicolor icons; declares `libxcb-cursor0`, `libxkbcommon-x11-0`, `libegl1`, … |
| `dist/TabForge-LinuxMint-x86_64.AppImage` | zstd-compressed, models included |
| `dist/usb/TabForge-LinuxMint-v1.0.0/` | portable folder (see below) |

To install the .deb:
```bash
sudo apt install ./dist/tabforge_1.0.0_amd64.deb
```

### Windows (installer + portable folder)

On Windows 10/11 with Python 3.11 installed (`py -3.11`), in PowerShell:
```powershell
.\build_windows.ps1
```
Options: `-SkipDeps`, `-Cuda`, `-NoInstaller`.

The script:
- fetches models and a static ffmpeg build;
- runs PyInstaller;
- smoke-tests the frozen CLI on a generated sine-wave file;
- compiles `packaging/windows/tabforge.iss` with **Inno Setup 6**. If `ISCC.exe` isn't found, it installs Inno Setup with winget or Chocolatey.

Outputs:

| File | Notes |
|---|---|
| `dist\TabForge-1.0.0-Windows11-Setup.exe` | per-user install (no admin needed; admin install offered), Start Menu shortcut, optional desktop icon, uninstaller, `.ico` with the WIN badge |
| `dist\usb\TabForge-Windows11-v1.0.0\` | portable folder |
| `dist\TabForge-Windows11-v1.0.0-portable.zip` | the same, zipped |

The executables are unsigned. SmartScreen will warn on first launch ("More info" → "Run anyway"); `README-Windows.txt` explains this for end users.

### USB bundle

From Linux:
```bash
./build_usb_bundle.sh --windows dist/TabForge-Windows11-v1.0.0-portable.zip
```
From Windows:
```powershell
.\build_usb_bundle.ps1 -Linux <folder-or-zip>
```

The script assembles `USB_ROOT/` and checks it with `scripts/check_usb_layout.py`. The checks are:
- no file of 4 GiB or more;
- no names that are invalid or reserved on Windows;
- no names that differ only by case;
- no symlinks;
- paths under 240 characters.

It then writes `dist/TabForge-USB-v1.0.0-Windows-Linux.zip`. Format the drive **exFAT** and extract the zip's *contents* to the drive root.

### CI

`.github/workflows/build.yml` runs four jobs:
1. **Tests** on `ubuntu-24.04` and `windows-latest`.
2. **build-linux**, which also installs the .deb and smoke-tests it under Xvfb. It also runs the portable launcher with forced copy-to-temp and no FUSE.
3. **build-windows**, which smoke-tests the portable GUI and fails if anything was written to `%APPDATA%`/`%LOCALAPPDATA%`.
4. **usb-bundle**, which merges both portable folders into the USB zip.

Each job uploads its outputs as artifacts. Linux deliberately uses `ubuntu-24.04` rather than `ubuntu-latest`: a binary built against a newer glibc would not start on Mint 22.

## Portable USB mode

```
USB_ROOT/
├── README_FIRST.txt
├── TabForge-Windows11-v1.0.0/
│   ├── TabForge.exe          (+ tabforge-cli.exe)
│   ├── _internal/            Python, Qt, torch, ffmpeg
│   ├── models/               Demucs + basic-pitch weights
│   ├── data/                 settings.ini, logs/, cache/  (created/used at runtime)
│   └── README-Windows.txt
└── TabForge-LinuxMint-v1.0.0/
    ├── TabForge-LinuxMint-x86_64.AppImage
    ├── Launch-TabForge.sh
    ├── TabForge.desktop
    ├── models/
    ├── data/
    └── README-Linux.txt
```

**Detection.** The app runs portable when a `data/` folder or a `portable.flag` file is next to the executable (for the AppImage, next to the `.AppImage` file), or when the launcher passes `--portable-root`. In portable mode it writes:
- settings to `data/settings.ini` (QSettings INI format, never the registry);
- logs to `data/logs/`;
- numba, torch and other caches to `data/cache/`.

Nothing goes to `%APPDATA%`, `~/.config` or `~/.cache`. Other details:
- **Temp files.** Scratch audio goes to the *host's* temp folder and is deleted on exit; folders left by a crash are cleaned on the next start.
- **XDG caches.** On Linux, fontconfig/Mesa/GTK caches go to `/tmp/tabforge-xdg-<uid>/`, which is reused between runs and never touches `~`.
- **Last folder.** It is stored both relative to the drive and absolute. If the drive letter or mount point changes, the relative path is resolved against the new location. If that folder is gone, the dialog falls back to the TabForge folder.
- **Models** load from the drive, never download, and load once per session. A splash screen shows during the cold start, which is slow from USB 2 sticks.

**Linux launcher.** `bash Launch-TabForge.sh` works even when the drive has no exec bit (exFAT is often mounted `noexec`):
1. It tries to make the AppImage executable. If the mount forbids that, it copies the AppImage once to an exec-capable host temp folder (`$XDG_RUNTIME_DIR`, `/tmp`, …), with a progress dialog. It reuses that copy until the AppImage on the drive changes.
2. Without FUSE (`libfuse2` is missing on fresh Ubuntu 24.04 / Mint 22), it uses `--appimage-extract-and-run`. Afterwards it removes the extracted files.
3. It always points the app at the drive's `data/` and `models/`.

`TabForge.desktop` lets you double-click from Nemo: choose *Allow Launching* / *Launch Anyway* the first time. It finds the launcher under `/media/<user>/<label>/`, `/run/media/…` or `/mnt/…`.

**Windows.** Double-click `TabForge.exe`. The SmartScreen step is described in `README-Windows.txt`. If you copied the folder from a downloaded zip, unblock the zip first (*Properties → Unblock*).

## Models

| Model | Size | Use | Source |
|---|---|---|---|
| Demucs `htdemucs` (`955717e8-8726e21a.th`) | 81 MB | source separation | dl.fbaipublicfiles.com, SHA-256 verified |
| basic-pitch `nmp.onnx` | 0.2 MB | guitar (and optional bass) transcription | from the `basic-pitch` wheel |

Both are **bundled** in every build (`models/` next to the executable, and inside the AppImage). The app runs fully offline from the first launch. The cost is about 81 MB per copy, which is small next to torch itself.

From source, run `scripts/fetch_models.py` once. If the Demucs weights are missing, the GUI offers to download them into the user models folder, or `data/../models` when portable. Without them, separation is disabled and everything else still works.

Larger or finer Demucs variants (`htdemucs_ft`, 4× the size and time) were not bundled. On typical guitar and bass material their quality gain is small compared with the extra minutes per song on CPU.

## Deviations from the requested stack

- **basic-pitch runs on ONNX, but its pip package is installed with `--no-deps`.**
  - basic-pitch 0.4.0 declares a hard TensorFlow dependency on Python ≥ 3.11.
  - TabForge imports only its constants and note-creation code and runs `nmp.onnx` with onnxruntime itself. The output matches the official ONNX inference path.
  - `pretty_midi`, `mir_eval` and `resampy`, which that code imports, are pinned in `requirements.txt`.
- **librosa is pinned to 0.11.0**, because the 1.x series needs Python ≥ 3.12.
- **setuptools < 81**: resampy still imports `pkg_resources`.
- **PySide6-Addons** is required alongside PySide6-Essentials, because QtMultimedia (playback) lives in Addons.
- **torch is the CPU build** by default. This keeps the bundles about 2.5 GB smaller; CUDA builds are opt-in with `--cuda` / `-Cuda`, as described above.

## Known limitations

- **Accuracy.** Expect errors on:
  - distorted guitars, where harmonics look like extra notes;
  - dense mixes, even after separation;
  - fast passages and strummed chords, where notes get merged or dropped;
  - bends and vibrato, which are not notated.

  Rhythm follows the detected beat, so rubato or tempo changes shift everything after them; use the BPM override for steady songs. Polyphony is capped at the instrument's string count.
- **Technique marks** are intentionally sparse. Slides come only from the pYIN bass path (glide detection). basic-pitch doesn't report pitch glides reliably enough to mark guitar slides.
- **The Windows build, installer and portable Windows folder were not run in this environment.** They are written to work, and CI builds and smoke-tests them on `windows-latest`, but they have not been verified by hand on Windows 11 here.
- **Linux testing** was done on a clean Ubuntu 24.04 root filesystem:
  - The .deb was installed with apt and only its declared dependencies.
  - The GUI ran under Xvfb.
  - The portable folder ran from an exFAT image mounted `noexec`, without FUSE, at two different mount points.

  It was not tested on a physical Mint 22 Cinnamon desktop. Double-clicking `TabForge.desktop` in Nemo was checked with `gio launch`, not by hand.
- **Size.** torch dominates. The Linux folder is about 1.3 GB unpacked, the .deb about 460 MB and the AppImage about 520 MB. The static ffmpeg adds about 140 MB uncompressed.
- **Models are stored twice.** On the USB, the Linux models sit inside the AppImage and in `models/`; the folder copy is the one used, so it can be replaced.
- **Start-up.** The first analysis after launch is slower (numba JIT compilation and model loading). JIT results are cached in `data/cache`, or the user cache when installed.
- **Long files** are limited to 1 hour. Separation on CPU takes roughly 0.3–1× the song's length.
- **macOS is not supported or built.**
- **The `.gp5` export** writes standard notation with tab, the tempo, the tuning, the capo (as the track offset) and h/p/slide marks. Guitar Pro may re-beam some rhythms.

## Project layout

```
src/tabforge/
  core/            engine: audio, separation, transcribe, tempo, quantize, fretting,
                   techniques, render, synth, pipeline, export/{midi,musicxml,gp5}
  gui/             PySide6: main_window, tab_view, note_editor, player, worker, settings
  cli.py           command line
  paths.py         install vs. portable locations, temp handling
  edition.py       "TabForge 1.0.0 — Windows 11 / Linux Mint Edition"
tests/             pytest suite (synthetic audio fixtures in conftest.py)
packaging/         PyInstaller spec, icons, linux/ (desktop, AppRun, launcher, deb control),
                   windows/ (Inno Setup script, READMEs), usb/
scripts/           fetch_models.py, fetch_ffmpeg.py, check_usb_layout.py
build_linux.sh  build_windows.ps1  build_usb_bundle.sh  build_usb_bundle.ps1
.github/workflows/build.yml
```

## Third-party software

TabForge bundles:
- Qt 6 / PySide6 (LGPLv3)
- PyTorch (BSD)
- Demucs (MIT) and its htdemucs weights (MIT)
- basic-pitch (Apache-2.0)
- librosa (ISC)
- onnxruntime (MIT)
- numpy and scipy (BSD)
- numba (BSD)
- soundfile / libsndfile (BSD / LGPL)
- soxr (LGPL)
- mido (MIT)
- PyGuitarPro (LGPLv3)
- FFmpeg (LGPL static build from BtbN/FFmpeg-Builds; the license is in `_internal/ffmpeg/LICENSE.txt`)

Qt and FFmpeg are dynamically or separately linked, and their sources are available from their projects.
