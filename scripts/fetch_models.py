#!/usr/bin/env python3
"""Put the model weights into ./models (or --dest) for bundling: run before building.

* models/demucs/955717e8-8726e21a.th + htdemucs.yaml   (~84 MB, from dl.fbaipublicfiles.com)
* models/basic_pitch/nmp.onnx                           (copied from the installed basic-pitch package)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import shutil
import sys
import urllib.request
from pathlib import Path

DEMUCS_FILE = "955717e8-8726e21a.th"
DEMUCS_URL = "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/" + DEMUCS_FILE
DEMUCS_SHA256 = "8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=str(Path(__file__).resolve().parents[1] / "models"))
    args = ap.parse_args()
    dest = Path(args.dest)
    (dest / "demucs").mkdir(parents=True, exist_ok=True)
    (dest / "basic_pitch").mkdir(parents=True, exist_ok=True)

    th = dest / "demucs" / DEMUCS_FILE
    if th.exists() and sha256(th) == DEMUCS_SHA256:
        print(f"ok   {th}")
    else:
        print(f"get  {DEMUCS_URL}")
        tmp = th.with_suffix(".part")
        with urllib.request.urlopen(DEMUCS_URL, timeout=60) as r, open(tmp, "wb") as fh:
            shutil.copyfileobj(r, fh, 1 << 20)
        if sha256(tmp) != DEMUCS_SHA256:
            tmp.unlink()
            print("checksum mismatch for Demucs weights", file=sys.stderr)
            return 1
        tmp.replace(th)
        print(f"ok   {th}")
    (dest / "demucs" / "htdemucs.yaml").write_text("models: ['955717e8']\n")

    spec = importlib.util.find_spec("basic_pitch")
    if not spec or not spec.origin:
        print("basic-pitch is not installed (pip install --no-deps basic-pitch==0.4.0)", file=sys.stderr)
        return 1
    onnx = Path(spec.origin).parent / "saved_models" / "icassp_2022" / "nmp.onnx"
    shutil.copy2(onnx, dest / "basic_pitch" / "nmp.onnx")
    print(f"ok   {dest / 'basic_pitch' / 'nmp.onnx'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
