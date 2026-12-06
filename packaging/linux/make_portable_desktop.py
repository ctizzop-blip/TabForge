#!/usr/bin/env python3
"""Generate the portable TabForge.desktop (Exec quoting per the Desktop Entry spec).

.desktop files cannot use relative paths, and GLib (Nemo) does not reliably
expand %k (the file's own location). So the launcher is found by trying %k
first, then the usual removable-media mount roots (/media/$USER/LABEL on Mint,
/run/media/..., /mnt/...).
"""

import sys
from pathlib import Path

SCRIPT = (
    'd="${0%/*}"; '
    '[ -f "$d/Launch-TabForge.sh" ] || for c in /media/*/*/TabForge-LinuxMint-v*/ /media/*/TabForge-LinuxMint-v*/ '
    '/run/media/*/*/TabForge-LinuxMint-v*/ /mnt/*/TabForge-LinuxMint-v*/ /mnt/TabForge-LinuxMint-v*/; '
    'do [ -f "$c/Launch-TabForge.sh" ] && d="$c" && break; done; '
    'if [ -f "$d/Launch-TabForge.sh" ]; then exec bash "$d/Launch-TabForge.sh"; fi; '
    'zenity --error --text="TabForge: open a terminal in the TabForge folder and run: bash Launch-TabForge.sh" '
    '|| notify-send TabForge "Open a terminal in the TabForge folder and run: bash Launch-TabForge.sh"'
)


def exec_quote(arg: str) -> str:
    # Desktop Entry spec: inside double quotes, escape " ` $ \ with a backslash.
    out = "".join("\\" + ch if ch in '"`$\\' else ch for ch in arg)
    return f'"{out}"'


def desktop_escape(value: str) -> str:
    # string-level escaping: backslash itself must be written as \\ ; field-code % as %%
    return value.replace("\\", "\\\\").replace("%", "%%")


def main() -> None:
    exec_line = "bash -c " + desktop_escape(exec_quote(SCRIPT)) + " %k"
    text = (
        "[Desktop Entry]\nType=Application\nVersion=1.0\n"
        "Name=TabForge 1.0.0 (Linux Mint Edition, portable)\n"
        "Comment=Runs TabForge from this USB drive\n"
        f"Exec={exec_line}\n"
        "Icon=audio-x-generic\nTerminal=false\nCategories=AudioVideo;Audio;Music;\n"
    )
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("TabForge-portable.desktop")
    out.write_text(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
