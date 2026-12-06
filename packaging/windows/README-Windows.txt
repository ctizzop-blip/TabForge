TabForge 1.0.0 — Windows 11 Edition (portable)
==============================================

Runs straight from this folder (for example on a USB drive). Nothing is
installed, nothing is written to the registry, %APPDATA% or the user profile.

START
  Double-click TabForge.exe.

  The first time, Windows SmartScreen may show "Windows protected your PC",
  because TabForge is not code-signed. To start it:
     1. click "More info"
     2. click "Run anyway"
  Windows remembers this for this copy of TabForge.exe.

  If Windows blocks the files after copying from a zip ("This file came from
  another computer"), right-click the .zip before extracting > Properties >
  tick "Unblock" > OK, then extract again.

FOLDERS
  TabForge.exe       the program (GUI)
  tabforge-cli.exe   command-line version, e.g.
                       tabforge-cli.exe song.mp3 --instrument bass --tuning EADG -o song.txt
  _internal\         bundled Python, Qt and ffmpeg.exe. Do not modify.
  models\            Demucs + basic-pitch model weights (works offline)
  data\              your settings (settings.ini), logs\ and cache\.
                     Delete its contents to reset TabForge.

Because the data\ folder exists next to TabForge.exe, TabForge runs in
portable mode automatically. All paths are relative to this folder, so it
keeps working when the USB drive gets a different letter (E:, F:, …).
Temporary audio (separated stems, the decoded file) goes to the computer's
%TEMP% folder for speed and to spare the USB drive, and is deleted when
TabForge closes.

REQUIREMENTS
  64-bit Windows 10 (1809+) or Windows 11, 4 GB RAM (8 GB recommended when
  "Separate instrument from mix" is on). Separation runs on the CPU in this
  build; a 4-minute song takes roughly 1–4 minutes depending on the computer.

TROUBLESHOOTING
  * Log file: data\logs\tabforge.log
  * "VCRUNTIME140.dll was not found": install the Microsoft Visual C++
    Redistributable (x64) — this is very rare on Windows 11.
  * Automatic transcription is a starting point. Click any fret number in the
    tab to change its string/fret or delete it.
