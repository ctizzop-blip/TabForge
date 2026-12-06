#!/usr/bin/env bash
# Assemble the portable USB layout and zip it:
#
#   USB_ROOT/README_FIRST.txt
#   USB_ROOT/TabForge-Windows11-v<ver>/   (from the Windows build; optional here)
#   USB_ROOT/TabForge-LinuxMint-v<ver>/   (from build_linux.sh)
#
# Usage: ./build_usb_bundle.sh [--windows DIR_OR_ZIP] [--linux DIR] [--out ZIP]
# Without --windows the zip holds only the Linux folder (the CI job merges both).
set -euo pipefail
cd "$(dirname "$0")"
VERSION="$(python3 -c 'import re;print(re.search(r"__version__ = \"(.+?)\"", open("src/tabforge/__init__.py").read())[1])')"
LINUX_DIR="dist/usb/TabForge-LinuxMint-v$VERSION"
WIN_SRC=""
OUT=""
while [ $# -gt 0 ]; do
    case "$1" in
        --windows) WIN_SRC="$2"; shift 2 ;;
        --linux) LINUX_DIR="$2"; shift 2 ;;
        --out) OUT="$2"; shift 2 ;;
        *) echo "unknown option $1"; exit 2 ;;
    esac
done
STAGE="build/usb_root/USB_ROOT"
rm -rf build/usb_root
mkdir -p "$STAGE"
cp packaging/usb/README_FIRST.txt "$STAGE/"
parts="Linux"
if [ -d "$LINUX_DIR" ]; then
    cp -r "$LINUX_DIR" "$STAGE/TabForge-LinuxMint-v$VERSION"
else
    echo "Linux folder $LINUX_DIR not found (run ./build_linux.sh first)"; exit 1
fi
if [ -n "$WIN_SRC" ]; then
    if [ -d "$WIN_SRC" ]; then
        cp -r "$WIN_SRC" "$STAGE/TabForge-Windows11-v$VERSION"
    else
        python3 -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$WIN_SRC" "$STAGE"
    fi
    [ -d "$STAGE/TabForge-Windows11-v$VERSION" ] || { echo "Windows folder missing after extract"; exit 1; }
    parts="Windows+Linux"
fi
python3 scripts/check_usb_layout.py "$STAGE"
[ -n "$OUT" ] || OUT="dist/TabForge-USB-v$VERSION-$(echo "$parts" | tr '+' '-').zip"
mkdir -p "$(dirname "$OUT")"
rm -f "$OUT"
# zip the CONTENTS of USB_ROOT, so it extracts straight onto the drive root
python3 - "$STAGE" "$OUT" <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
    for dp, dn, fn in os.walk(src):
        dn.sort()
        rel_dir = os.path.relpath(dp, src)
        if rel_dir != "." and not fn and not dn:
            z.writestr(rel_dir.replace(os.sep, "/") + "/", "")  # keep empty folders (data/)
        for f in sorted(fn):
            full = os.path.join(dp, f)
            arc = os.path.relpath(full, src).replace(os.sep, "/")
            # already-compressed payloads are stored as-is; everything else deflated (streamed)
            ctype = zipfile.ZIP_STORED if f.endswith((".AppImage", ".th", ".onnx")) else zipfile.ZIP_DEFLATED
            z.write(full, arc, compress_type=ctype)
PY
echo "USB bundle: $OUT ($(du -h "$OUT" | cut -f1)) — extract its contents to the root of the USB drive."
