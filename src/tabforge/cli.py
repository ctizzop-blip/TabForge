"""Command-line interface: ``tabforge input.mp3 --instrument bass --tuning EADG -o out.txt``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .edition import full_title


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tabforge",
        description=f"{full_title()}: turn a .wav/.mp3 recording into guitar or bass tablature.",
        epilog="Automatic transcription is a starting point: check the result by ear.")
    p.add_argument("input", help="audio file (.wav or .mp3)")
    p.add_argument("-o", "--output", action="append", default=[],
                   help="output file; format from extension: .txt .mid .musicxml .gp5 "
                        "(repeatable; default: print ASCII tab)")
    p.add_argument("-i", "--instrument", choices=["guitar", "bass", "bass5"], default="guitar")
    p.add_argument("--strings", type=int, choices=[4, 5, 6], help="shortcut: --instrument bass --strings 5")
    p.add_argument("-t", "--tuning", default="standard",
                   help="preset name (e.g. 'Drop D', DADGAD, EADG, BEADG) or notes, e.g. 'D2 A2 D3 G3 B3 E4'")
    p.add_argument("--capo", type=int, default=0, help="capo fret (guitar)")
    p.add_argument("--no-separation", action="store_true", help="skip Demucs (input is a solo instrument)")
    p.add_argument("--bass-method", choices=["pyin", "basic-pitch"], default="pyin")
    p.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    p.add_argument("--bpm", type=float, help="override detected tempo")
    p.add_argument("--time-sig", default="4/4", help="time signature, e.g. 3/4 or 6/8")
    p.add_argument("--grid", choices=["16", "8"], default="16", help="quantize to 1/16 or 1/8 notes")
    p.add_argument("--min-confidence", type=float, default=0.3, help="drop notes below this confidence (0–1)")
    p.add_argument("--no-techniques", action="store_true", help="omit h/p/slide marks")
    p.add_argument("--width", type=int, default=100, help="ASCII tab line width")
    p.add_argument("--portable-root", help=argparse.SUPPRESS)
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from .logging_setup import setup_logging
    from .paths import init_paths

    paths = init_paths(args.portable_root)
    setup_logging(paths, console=not args.quiet)

    from .core.errors import CancelledError, TabForgeError
    from .core.export import export
    from .core.pipeline import AnalysisOptions, CancelToken, TabOptions, analyze, build_tab
    from .core.render import render_ascii
    from .core.tuning import TuningError, get_tuning

    instrument = args.instrument
    if args.strings == 5:
        instrument = "bass5"
    elif args.strings == 4 and instrument == "guitar":
        instrument = "bass"
    if instrument == "bass" and args.tuning.upper().replace(" ", "") == "BEADG":
        instrument = "bass5"
    try:
        tuning = get_tuning(instrument, args.tuning)
        num, den = (int(x) for x in args.time_sig.split("/"))
    except (TuningError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    last = [-1]

    def progress(frac: float, msg: str) -> None:
        pct = int(frac * 100)
        if not args.quiet and pct != last[0]:
            last[0] = pct
            print(f"\r[{pct:3d}%] {msg:<60}", end="", file=sys.stderr, flush=True)

    token = CancelToken()
    try:
        raw = analyze(args.input, AnalysisOptions(instrument, not args.no_separation, args.bass_method,
                                                  args.device, tuning), progress, token)
        if not args.quiet:
            print(file=sys.stderr)
        tab = build_tab(raw, TabOptions(tuning, args.capo, args.min_confidence, args.bpm, (num, den),
                                        4 if args.grid == "16" else 2, not args.no_techniques))
    except KeyboardInterrupt:
        token.cancel()
        print("\ncancelled", file=sys.stderr)
        return 130
    except CancelledError:
        return 130
    except TabForgeError as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        return 1
    for w in raw.warnings:
        print(f"warning: {w}", file=sys.stderr)
    if tab.dropped and not args.quiet:
        print(f"note: {tab.dropped} note(s) could not be placed on this instrument/tuning", file=sys.stderr)
    if not args.output:
        sys.stdout.write(render_ascii(tab, techniques=not args.no_techniques, width=args.width).text)
    for out in args.output:
        try:
            path = export(tab, out, techniques=not args.no_techniques)
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"wrote {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
