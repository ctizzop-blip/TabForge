"""``python -m tabforge`` and the TabForge executable.

* No arguments, or just a file (e.g. "Open with TabForge" from the file
  manager): open the GUI.
* ``cli`` as the first argument, or any CLI-only option (``-o``,
  ``--instrument``, ``--help``…): run the command-line tool, so
  ``tabforge song.mp3 --instrument bass --tuning EADG -o out.txt`` works.
"""

import sys

CLI_OPTIONS = {
    "-o", "--output", "-i", "--instrument", "--strings", "-t", "--tuning", "--capo", "--no-separation",
    "--bass-method", "--device", "--bpm", "--time-sig", "--grid", "--min-confidence", "--no-techniques",
    "--width", "-q", "--quiet", "-h", "--help", "--version",
}


def wants_cli(args: list[str]) -> bool:
    if args and args[0] == "cli":
        return True
    return any(a.split("=", 1)[0] in CLI_OPTIONS for a in args)


def main() -> int:
    args = sys.argv[1:]
    if wants_cli(args):
        from .cli import main as cli_main

        return cli_main(args[1:] if args and args[0] == "cli" else args)
    from .gui.app import main as gui_main

    return gui_main(args)


if __name__ == "__main__":
    sys.exit(main())
