"""Audio input: validation, decoding (bundled ffmpeg or libsndfile) and chunked reading.

Every input is first converted to a normalized temporary WAV (44.1 kHz,
float32, original channel count up to 2) in the session temp folder. Later
stages read it in chunks, so long files never have to sit in memory as a
whole stereo array.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import numpy as np
import soundfile as sf

from .errors import CancelledError, TabForgeError, UnsupportedFileError

log = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = (".wav", ".mp3")
WORK_SR = 44100
MAX_DURATION_S = 60 * 60  # hard limit: one hour

ProgressFn = Callable[[float, str], None]
CancelFn = Callable[[], bool]


@dataclass
class AudioInfo:
    source: Path
    wav_path: Path  # normalized temp WAV
    sr: int
    channels: int
    frames: int

    @property
    def duration(self) -> float:
        return self.frames / self.sr


def check_supported(path: str | os.PathLike) -> Path:
    """Raise UnsupportedFileError with a clear message for anything but .wav/.mp3."""
    p = Path(path)
    if not p.exists():
        raise UnsupportedFileError(f"File not found: {p}")
    if p.is_dir():
        raise UnsupportedFileError(f"{p.name} is a folder, not an audio file.")
    ext = p.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileError(
            f"'{p.name}' is not supported. TabForge accepts .wav and .mp3 files only"
            + (f" (got '{ext}')." if ext else "."))
    with open(p, "rb") as fh:
        head = fh.read(12)
    if len(head) < 4:
        raise UnsupportedFileError(f"'{p.name}' is empty or truncated.")
    if ext == ".wav" and not (head[:4] in (b"RIFF", b"RF64", b"BW64") and head[8:12] in (b"WAVE", b"")):
        raise UnsupportedFileError(f"'{p.name}' has a .wav extension but is not a WAV file.")
    if ext == ".mp3" and not (head[:3] == b"ID3" or (head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)):
        raise UnsupportedFileError(f"'{p.name}' has a .mp3 extension but does not look like an MP3 file.")
    return p


def find_ffmpeg() -> str | None:
    """Bundled ffmpeg first, then TABFORGE_FFMPEG, then PATH."""
    exe = "ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg"
    env = os.environ.get("TABFORGE_FFMPEG")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env))
    if getattr(sys, "frozen", False):
        candidates.append(Path(getattr(sys, "_MEIPASS", "")) / "ffmpeg" / exe)
        candidates.append(Path(getattr(sys, "_MEIPASS", "")) / exe)
        candidates.append(Path(sys.executable).parent / exe)
    for c in candidates:
        if c.is_file():
            return str(c)
    return shutil.which("ffmpeg")


def _subprocess_flags() -> dict:
    if sys.platform.startswith("win"):
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def _decode_with_ffmpeg(ffmpeg: str, src: Path, dst: Path, cancel: CancelFn | None) -> None:
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-vn", "-ac", "2", "-ar", str(WORK_SR), "-c:a", "pcm_f32le", "-f", "wav", str(dst)]
    log.info("ffmpeg decode: %s", " ".join(cmd[:1] + cmd[7:]))
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **_subprocess_flags())
    while True:
        try:
            _, err = proc.communicate(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            if cancel and cancel():
                proc.kill()
                proc.communicate()
                raise CancelledError()
    if proc.returncode != 0:
        msg = err.decode(errors="replace").strip().splitlines()
        raise TabForgeError(f"Could not decode '{src.name}': {msg[-1] if msg else 'ffmpeg failed'}")


def _decode_with_soundfile(src: Path, dst: Path, cancel: CancelFn | None) -> None:
    import soxr

    try:
        info = sf.info(str(src))
    except Exception as exc:  # noqa: BLE001
        raise TabForgeError(f"Could not read '{src.name}': {exc}") from exc
    channels = min(info.channels, 2)
    resampler = soxr.ResampleStream(info.samplerate, WORK_SR, channels, dtype="float32") \
        if info.samplerate != WORK_SR else None
    with sf.SoundFile(str(dst), "w", WORK_SR, channels, subtype="FLOAT", format="WAV") as out:
        for block in sf.blocks(str(src), blocksize=WORK_SR * 10, dtype="float32", always_2d=True):
            if cancel and cancel():
                raise CancelledError()
            block = block[:, :channels]
            if resampler is not None:
                block = resampler.resample_chunk(np.ascontiguousarray(block))
            out.write(block)
        if resampler is not None:
            tail = resampler.resample_chunk(np.zeros((0, channels), dtype="float32"), last=True)
            if len(tail):
                out.write(tail)


def prepare_audio(path: str | os.PathLike, workdir: Path, cancel: CancelFn | None = None) -> AudioInfo:
    """Validate and decode an input file to a normalized WAV inside ``workdir``."""
    src = check_supported(path)
    workdir.mkdir(parents=True, exist_ok=True)
    dst = workdir / "input.wav"
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        try:
            _decode_with_ffmpeg(ffmpeg, src, dst, cancel)
        except CancelledError:
            raise
        except (TabForgeError, OSError) as exc:
            log.warning("ffmpeg failed (%s); falling back to libsndfile", exc)
            _decode_with_soundfile(src, dst, cancel)
    else:
        log.info("ffmpeg not found; decoding with libsndfile")
        _decode_with_soundfile(src, dst, cancel)
    info = sf.info(str(dst))
    if info.frames == 0:
        raise TabForgeError(f"'{src.name}' contains no audio.")
    if info.frames / info.samplerate > MAX_DURATION_S:
        raise TabForgeError(f"'{src.name}' is longer than {MAX_DURATION_S // 60} minutes.")
    return AudioInfo(src, dst, info.samplerate, info.channels, info.frames)


def iter_blocks(wav_path: Path, block_s: float, overlap_s: float = 0.0,
                mono: bool = False) -> Iterator[tuple[int, np.ndarray]]:
    """Yield (start_frame, block[channels, n]) with optional overlap between blocks."""
    info = sf.info(str(wav_path))
    block = int(block_s * info.samplerate)
    hop = block - int(overlap_s * info.samplerate)
    with sf.SoundFile(str(wav_path)) as f:
        start = 0
        while start < info.frames:
            f.seek(start)
            data = f.read(block, dtype="float32", always_2d=True).T
            if mono:
                data = data.mean(axis=0, keepdims=True)
            yield start, data
            if start + block >= info.frames:
                break
            start += hop


def read_mono(wav_path: Path, sr: int) -> np.ndarray:
    """Read a whole WAV as mono at ``sr`` (resampling block-wise with soxr)."""
    import soxr

    info = sf.info(str(wav_path))
    if info.samplerate == sr:
        parts = [b.mean(axis=1) for b in sf.blocks(str(wav_path), blocksize=sr * 30, dtype="float32",
                                                    always_2d=True)]
        return np.concatenate(parts).astype(np.float32) if parts else np.zeros(0, np.float32)
    rs = soxr.ResampleStream(info.samplerate, sr, 1, dtype="float32")
    parts = []
    for b in sf.blocks(str(wav_path), blocksize=info.samplerate * 30, dtype="float32", always_2d=True):
        parts.append(rs.resample_chunk(np.ascontiguousarray(b.mean(axis=1))))
    parts.append(rs.resample_chunk(np.zeros(0, np.float32), last=True))
    return np.concatenate(parts).astype(np.float32)
