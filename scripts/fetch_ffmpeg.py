#!/usr/bin/env python3
"""Download a static LGPL ffmpeg build (BtbN/FFmpeg-Builds) for bundling.

  python scripts/fetch_ffmpeg.py --platform linux   -> build/ffmpeg/linux/ffmpeg
  python scripts/fetch_ffmpeg.py --platform windows -> build/ffmpeg/windows/ffmpeg.exe

LGPL builds are used so the bundled binary carries no GPL obligations beyond
offering its source (see README, "Third-party licenses"). Set FFMPEG_URL to
pin an exact archive; the SHA-256 of whatever was downloaded is printed and
written next to the binary for the build log.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
BRANCHES = ["n8.1", "n8.0", "n7.1", "master"]


def candidates(platform: str) -> list[str]:
    if os.environ.get("FFMPEG_URL"):
        return [os.environ["FFMPEG_URL"]]
    arch, ext = ("win64", "zip") if platform == "windows" else ("linux64", "tar.xz")
    out = []
    for b in BRANCHES:
        if b == "master":
            out.append(f"{BASE}ffmpeg-master-latest-{arch}-lgpl.{ext}")
        else:
            out.append(f"{BASE}ffmpeg-{b}-latest-{arch}-lgpl-{b[1:]}.{ext}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", choices=["linux", "windows"], required=True)
    ap.add_argument("--dest", default=str(Path(__file__).resolve().parents[1] / "build" / "ffmpeg"))
    args = ap.parse_args()
    dest = Path(args.dest) / args.platform
    exe = "ffmpeg.exe" if args.platform == "windows" else "ffmpeg"
    if (dest / exe).exists():
        print(f"ok   {dest / exe} (cached)")
        return 0
    data = None
    for url in candidates(args.platform):
        try:
            print(f"try  {url}")
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read()
            break
        except urllib.error.HTTPError as exc:
            print(f"     {exc.code}")
    if data is None:
        print("could not download ffmpeg", file=sys.stderr)
        return 1
    sha = hashlib.sha256(data).hexdigest()
    dest.mkdir(parents=True, exist_ok=True)
    found = False
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                base = name.rsplit("/", 1)[-1]
                if base in (exe, "LICENSE.txt") and "/bin/" in name or base == "LICENSE.txt":
                    with z.open(name) as src, open(dest / base, "wb") as out:
                        shutil.copyfileobj(src, out)
                    found |= base == exe
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
            for m in t.getmembers():
                base = m.name.rsplit("/", 1)[-1]
                if (base == exe and "/bin/" in m.name) or base == "LICENSE.txt":
                    f = t.extractfile(m)
                    if f:
                        with open(dest / base, "wb") as out:
                            shutil.copyfileobj(f, out)
                        found |= base == exe
        (dest / exe).chmod(0o755)
    if not found:
        print("ffmpeg binary not found in archive", file=sys.stderr)
        return 1
    (dest / "SOURCE.txt").write_text(f"{url}\nsha256 {sha}\n")
    print(f"ok   {dest / exe}  sha256={sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
