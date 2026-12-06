#!/usr/bin/env bash
# TabForge 1.0.0 — Linux Mint Edition: portable launcher.
#
# Run it with:   bash Launch-TabForge.sh
# (no execute permission needed, so it works from exFAT/FAT32 USB drives).
#
# 1. Uses the data/ and models/ folders next to this script (portable mode).
# 2. Runs the AppImage in place if the drive allows executing files.
#    Otherwise copies it once to a temp folder on this computer, makes it
#    executable and runs it from there (the copy is reused next time).
# 3. If FUSE is not available, falls back to --appimage-extract-and-run.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
APP_NAME="TabForge-LinuxMint-x86_64.AppImage"
APP="$HERE/$APP_NAME"
export TABFORGE_PORTABLE_ROOT="$HERE"

log() { echo "[TabForge launcher] $*" >&2; }
alert() {
    log "$*"
    if command -v zenity >/dev/null 2>&1; then
        zenity --error --title="TabForge" --text="$*" >/dev/null 2>&1 || true
    elif command -v notify-send >/dev/null 2>&1; then
        notify-send "TabForge" "$*" || true
    fi
}

if [ "$(uname -m)" != "x86_64" ]; then
    alert "This TabForge build needs a 64-bit Intel/AMD (x86_64) computer."
    exit 1
fi
if [ ! -f "$APP" ]; then
    alert "Cannot find $APP_NAME next to this launcher ($HERE)."
    exit 1
fi
mkdir -p "$HERE/data" 2>/dev/null || log "warning: $HERE/data is not writable; settings will not be saved"

# --- can this AppImage execute where it is? -------------------------------
can_exec() {
    # $1: file. Try to make it executable, then ask the AppImage runtime for its
    # version (this does not mount anything, so it works without FUSE).
    [ -x "$1" ] || chmod +x "$1" 2>/dev/null || true
    [ -x "$1" ] || return 1
    timeout 20 "$1" --appimage-version >/dev/null 2>&1
}

dir_allows_exec() {
    # $1: directory. Write a tiny script and try to run it (detects noexec mounts).
    local d="$1" probe
    [ -n "$d" ] && mkdir -p "$d" 2>/dev/null && [ -w "$d" ] || return 1
    probe="$d/.tabforge-exec-probe-$$"
    printf '#!/bin/sh\nexit 0\n' >"$probe" 2>/dev/null && chmod +x "$probe" 2>/dev/null && "$probe" 2>/dev/null
    local rc=$?
    rm -f "$probe"
    return $rc
}

RUN="$APP"
if [ "${TABFORGE_FORCE_COPY:-0}" = "1" ] || ! can_exec "$APP"; then
    log "The drive does not allow running programs; using a copy on this computer."
    size=$(stat -c %s "$APP")
    mtime=$(stat -c %Y "$APP")
    target=""
    for base in "${XDG_RUNTIME_DIR:-}" "${TMPDIR:-/tmp}" /var/tmp "${HOME:-}/.cache"; do
        [ -n "$base" ] || continue
        cand="$base/tabforge-$(id -u)"
        if dir_allows_exec "$cand"; then target="$cand"; break; fi
    done
    if [ -z "$target" ]; then
        alert "No folder on this computer allows running programs (all temp folders are mounted noexec)."
        exit 1
    fi
    copy="$target/TabForge-1.0.0-$size-$mtime.AppImage"
    if [ ! -f "$copy" ] || [ "$(stat -c %s "$copy")" != "$size" ]; then
        rm -f "$target"/TabForge-*.AppImage 2>/dev/null
        log "Copying $APP_NAME to $target (first launch on this computer, may take a minute)…"
        if command -v zenity >/dev/null 2>&1 && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
            ( cp "$APP" "$copy.part" ; echo done ) | zenity --progress --pulsate --auto-close --no-cancel \
                --title="TabForge" --text="Preparing TabForge on this computer (first launch only)…" 2>/dev/null
        else
            cp "$APP" "$copy.part"
        fi
        mv -f "$copy.part" "$copy" || { alert "Copying the AppImage failed (disk full?)."; exit 1; }
    fi
    chmod +x "$copy"
    RUN="$copy"
fi

# --- FUSE available? ------------------------------------------------------
EXTRACT=0
if [ "${TABFORGE_NO_FUSE:-0}" = "1" ]; then
    EXTRACT=1
elif [ ! -e /dev/fuse ] || ! { command -v fusermount3 >/dev/null 2>&1 || command -v fusermount >/dev/null 2>&1; }; then
    log "FUSE is not available; using --appimage-extract-and-run (slower start)."
    EXTRACT=1
fi

run_app() {
    if [ "$EXTRACT" = "1" ]; then
        "$RUN" --appimage-extract-and-run --portable-root "$HERE" "$@"
    else
        "$RUN" --portable-root "$HERE" "$@"
    fi
}

errlog="$(mktemp "${TMPDIR:-/tmp}/tabforge-launch.XXXXXX")"
run_app "$@" 2> >(tee "$errlog" >&2)
rc=$?
wait 2>/dev/null
if [ $rc -ne 0 ] && [ "$EXTRACT" = "0" ] && grep -qiE "fuse|fusermount|squashfs" "$errlog"; then
    log "Mounting the AppImage failed; retrying with --appimage-extract-and-run."
    EXTRACT=1
    run_app "$@"
    rc=$?
fi
rm -f "$errlog"
if [ "$EXTRACT" = "1" ]; then
    # The AppImage runtime leaves its extraction (~1.3 GB) in the temp folder: remove ours.
    for d in "${TMPDIR:-/tmp}"/appimage_extracted_*; do
        [ -d "$d" ] && [ -O "$d" ] && [ -x "$d/usr/lib/tabforge/TabForge" ] && rm -rf -- "$d"
    done
fi
exit $rc
