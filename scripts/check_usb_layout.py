#!/usr/bin/env python3
"""Check a folder tree is safe to copy to an exFAT/FAT32 USB drive used by Windows and Linux.

Fails on:
  * files of 4 GiB or more (FAT32 limit)
  * names invalid on Windows (<>:"\\|?* and control chars, trailing dot/space,
    reserved names such as CON, NUL, COM1)
  * names differing only by case in the same folder (exFAT/FAT are case-insensitive)
  * symbolic links (not supported on exFAT/FAT32)
  * paths longer than 240 characters (Windows MAX_PATH margin, measured from the drive root)
Usage: check_usb_layout.py DIR [DIR...]
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

FAT32_MAX = 4 * 1024 ** 3 - 1
BAD_CHARS = re.compile(r'[<>:"\\|?*\x00-\x1f]')
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MAX_PATH = 240


def check(root: Path) -> list[str]:
    problems: list[str] = []
    base = root.parent  # paths are measured from the folder that will be the drive root
    total = 0
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        seen: dict[str, str] = {}
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(base)
            if p.is_symlink():
                problems.append(f"symlink (unsupported on exFAT/FAT32): {rel}")
            if BAD_CHARS.search(name):
                problems.append(f"invalid character for Windows: {rel}")
            if name.endswith((".", " ")):
                problems.append(f"trailing dot/space: {rel}")
            if name.split(".")[0].upper() in RESERVED:
                problems.append(f"reserved Windows name: {rel}")
            low = name.lower()
            if low in seen:
                problems.append(f"case-only name clash: {rel} vs {seen[low]}")
            seen[low] = name
            if len("X:\\" + str(rel)) > MAX_PATH:
                problems.append(f"path too long ({len(str(rel))}): {rel}")
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            size = p.stat().st_size
            total += size
            count += 1
            if size > FAT32_MAX:
                problems.append(f"file over 4 GiB (FAT32 limit): {p.relative_to(base)} ({size / 1e9:.2f} GB)")
    print(f"{root}: {count} files, {total / 1e6:.0f} MB, {len(problems)} problem(s)")
    return problems


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    problems = []
    for d in sys.argv[1:]:
        problems += check(Path(d).resolve())
    for p in problems[:50]:
        print("  PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
