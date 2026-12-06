#!/usr/bin/env bash
# Build TabForge for Linux Mint / Ubuntu (x86_64):
#   dist/tabforge_<ver>_amd64.deb                      installable package
#   dist/TabForge-LinuxMint-x86_64.AppImage            portable single file
#   dist/usb/TabForge-LinuxMint-v<ver>/                portable USB folder (see build_usb_bundle.sh)
#
# Usage: ./build_linux.sh [--skip-deps] [--cuda]
#   --skip-deps   reuse the existing build venv (.venv-build)
#   --cuda        bundle CUDA-enabled torch instead of the CPU build (adds ~2.5 GB)
#
# Needs: python3.11 (with venv), dpkg-deb, curl or wget. appimagetool is downloaded.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
VERSION="$(python3 -c 'import re;print(re.search(r"__version__ = \"(.+?)\"", open("src/tabforge/__init__.py").read())[1])')"
EDITION="LinuxMint"
VENV="$ROOT/.venv-build"
SKIP_DEPS=0
CUDA=0
for a in "$@"; do
    case "$a" in
        --skip-deps) SKIP_DEPS=1 ;;
        --cuda) CUDA=1 ;;
        *) echo "unknown option $a"; exit 2 ;;
    esac
done
step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

step "TabForge $VERSION — $EDITION build"
PY=python3.11
command -v $PY >/dev/null || { echo "python3.11 is required (sudo apt install python3.11 python3.11-venv)"; exit 1; }
command -v dpkg-deb >/dev/null || { echo "dpkg-deb is required"; exit 1; }

if [ "$SKIP_DEPS" = 0 ] || [ ! -x "$VENV/bin/python" ]; then
    step "Python environment"
    $PY -m venv "$VENV"
    "$VENV/bin/python" -m pip install -q --upgrade pip wheel
    "$VENV/bin/pip" install -q -r requirements-dev.txt
    "$VENV/bin/pip" install -q --no-deps -r requirements-nodeps.txt
    if [ "$CUDA" = 1 ]; then
        "$VENV/bin/pip" install -q --force-reinstall --no-deps "torch==2.15.0" --index-url https://download.pytorch.org/whl/cu128
    fi
    "$VENV/bin/pip" install -q --no-deps -e .
fi
PYB="$VENV/bin/python"

step "Models and ffmpeg"
"$PYB" scripts/fetch_models.py
"$PYB" scripts/fetch_ffmpeg.py --platform linux

step "PyInstaller (onedir)"
rm -rf build/pyi build/dist/TabForge
"$PYB" -m PyInstaller packaging/tabforge.spec --noconfirm --distpath build/dist --workpath build/pyi --log-level WARN
BUNDLE="$ROOT/build/dist/TabForge"
cp -r models "$BUNDLE/models"
mkdir -p dist

# ------------------------------------------------------------------ .deb
step ".deb package"
PKG="$ROOT/build/deb/tabforge_${VERSION}_amd64"
rm -rf "$ROOT/build/deb"
mkdir -p "$PKG/DEBIAN" "$PKG/opt/tabforge" "$PKG/usr/bin" "$PKG/usr/share/applications" "$PKG/usr/share/doc/tabforge"
cp -a "$BUNDLE/." "$PKG/opt/tabforge/"
ln -s /opt/tabforge/TabForge "$PKG/usr/bin/tabforge"
ln -s /opt/tabforge/tabforge-cli "$PKG/usr/bin/tabforge-cli"
cp packaging/linux/tabforge.desktop "$PKG/usr/share/applications/tabforge.desktop"
for s in 48 128 256; do
    d="$PKG/usr/share/icons/hicolor/${s}x${s}/apps"
    mkdir -p "$d"
    cp "packaging/icons/tabforge-linux-$s.png" "$d/tabforge.png"
done
cp README.md "$PKG/usr/share/doc/tabforge/README.md"
cp build/ffmpeg/linux/LICENSE.txt "$PKG/usr/share/doc/tabforge/ffmpeg-LICENSE.txt"
SIZE_KB=$(du -sk "$PKG" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE_KB@/$SIZE_KB/" packaging/linux/deb-control.in > "$PKG/DEBIAN/control"
cat > "$PKG/DEBIAN/postinst" <<'EOS'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
exit 0
EOS
cp "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"
find "$PKG/opt" -type d -exec chmod 755 {} +
dpkg-deb --root-owner-group -Zxz --build "$PKG" "dist/tabforge_${VERSION}_amd64.deb" >/dev/null
echo "  dist/tabforge_${VERSION}_amd64.deb"

# ------------------------------------------------------------------ AppImage
step "AppImage"
APPDIR="$ROOT/build/AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib/tabforge" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$BUNDLE/." "$APPDIR/usr/lib/tabforge/"
cp packaging/linux/AppRun "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun"
cp packaging/linux/tabforge.desktop "$APPDIR/tabforge.desktop"
cp packaging/linux/tabforge.desktop "$APPDIR/usr/share/applications/"
cp packaging/icons/tabforge-linux-256.png "$APPDIR/tabforge.png"
cp packaging/icons/tabforge-linux-256.png "$APPDIR/usr/share/icons/hicolor/256x256/apps/tabforge.png"
ln -sf tabforge.png "$APPDIR/.DirIcon"
TOOL="$ROOT/build/appimagetool-x86_64.AppImage"
if [ ! -x "$TOOL" ]; then
    curl -fsSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$TOOL"
fi
APPIMAGE_OUT="dist/TabForge-${EDITION}-x86_64.AppImage"
# extract-and-run: works on build hosts and CI runners without FUSE
ARCH=x86_64 VERSION="$VERSION" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream --comp zstd "$APPDIR" "$APPIMAGE_OUT" >/dev/null
chmod +x "$APPIMAGE_OUT"
echo "  $APPIMAGE_OUT ($(du -h "$APPIMAGE_OUT" | cut -f1))"

# ------------------------------------------------------------------ portable USB folder
step "Portable USB folder"
USBDIR="dist/usb/TabForge-${EDITION}-v${VERSION}"
rm -rf "$USBDIR"
mkdir -p "$USBDIR/data" "$USBDIR/models"
cp "$APPIMAGE_OUT" "$USBDIR/"
cp packaging/linux/Launch-TabForge.sh "$USBDIR/"
"$PYB" packaging/linux/make_portable_desktop.py "$USBDIR/TabForge.desktop"
cp packaging/linux/README-Linux.txt "$USBDIR/"
cp -r models/. "$USBDIR/models/"
printf 'TabForge portable data folder: settings.ini, logs/ and cache/ are kept here.\nDelete this folder'"'"'s contents to reset TabForge.\n' > "$USBDIR/data/README.txt"
chmod +x "$USBDIR/Launch-TabForge.sh" "$USBDIR/TabForge.desktop" "$USBDIR/$(basename "$APPIMAGE_OUT")"
"$PYB" scripts/check_usb_layout.py "$USBDIR"
echo "  $USBDIR"

step "Done"
ls -la dist
