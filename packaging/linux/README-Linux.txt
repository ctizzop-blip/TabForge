TabForge 1.0.0 — Linux Mint Edition (portable)
==============================================

Runs straight from this folder. Nothing is installed on the computer.
Tested target: Linux Mint 22 (Cinnamon) / Ubuntu 24.04, 64-bit (x86_64).

START
  * Double-click "TabForge.desktop" in the file manager (Nemo). The first time,
    Nemo may say the launcher is untrusted: choose "Launch Anyway" (or
    right-click > Properties > Permissions > "Allow executing file as program",
    which is not possible on exFAT drives, so "Launch Anyway" is the way).
  * Or open a terminal in this folder and run:
        bash Launch-TabForge.sh

  USB drives formatted exFAT or FAT32 usually do not allow running programs.
  The launcher detects this, copies the AppImage once to a temporary folder on
  this computer (/run/user/<id> or /tmp) and runs it from there. Your settings,
  logs and models still come from this USB folder.

  If FUSE is missing (some minimal systems), the launcher automatically uses
  "--appimage-extract-and-run" instead. This works but starts more slowly.

FOLDERS
  TabForge-LinuxMint-x86_64.AppImage  the program (includes Python, Qt, ffmpeg
                                      and the models)
  models/   Demucs + basic-pitch model weights used in portable mode
  data/     your settings (settings.ini), logs/ and cache/. Delete it to
            reset TabForge; it is re-created on the next start.

Temporary audio (separated stems, the decoded file) is written to this
computer's /tmp, not to the USB drive, and deleted when TabForge closes.

COMMAND LINE
    bash Launch-TabForge.sh                        # GUI
    ./TabForge-LinuxMint-x86_64.AppImage cli song.mp3 --instrument bass \
        --tuning EADG -o song.txt                  # CLI (needs an exec-capable copy)

TROUBLESHOOTING
  * "cannot open shared object file": install the Qt basics once:
        sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1
  * Log file: data/logs/tabforge.log
  * Automatic transcription is a starting point. Correct the tab by ear;
    click any fret number in the tab to change or delete it.
