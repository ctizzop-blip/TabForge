from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True, scope="session")
def _isolated_paths(tmp_path_factory):
    """Run every test with app data in a throwaway folder (never the real ~/.config)."""
    base = tmp_path_factory.mktemp("appdata")
    os.environ["XDG_CONFIG_HOME"] = str(base / "config")
    os.environ["XDG_STATE_HOME"] = str(base / "state")
    os.environ["XDG_CACHE_HOME"] = str(base / "cache")
    os.environ["XDG_DATA_HOME"] = str(base / "data")
    os.environ["APPDATA"] = str(base / "roaming")
    os.environ["LOCALAPPDATA"] = str(base / "local")
    os.environ.pop("TABFORGE_PORTABLE_ROOT", None)
    from tabforge import paths

    paths.init_paths(apply_env=False)
    yield


def pluck(pitch: int, dur: float, sr: int, harmonics: int = 6, decay: float = 2.5) -> np.ndarray:
    t = np.arange(int(sr * dur)) / sr
    f = 440.0 * 2 ** ((pitch - 69) / 12)
    w = sum((0.8 ** k) * np.sin(2 * np.pi * f * (k + 1) * t) for k in range(harmonics))
    return w * np.exp(-decay * t)


def make_sequence(events: list[tuple[list[int], float]], bpm: float = 120, sr: int = 44100,
                  lead_in: float = 0.5, gain: float = 0.12) -> np.ndarray:
    """events: (pitches, beats). Returns mono audio with each event plucked on the beat grid."""
    beat = 60.0 / bpm
    total = lead_in + sum(b for _, b in events) * beat + 1.0
    y = np.zeros(int(sr * total))
    pos = lead_in
    for pitches, beats in events:
        for p in pitches:
            w = pluck(p, beats * beat * 0.95, sr)
            s = int(pos * sr)
            y[s:s + len(w)] += gain * w
        pos += beats * beat
    return y


@pytest.fixture
def wav_factory(tmp_path):
    def _make(name: str, y: np.ndarray, sr: int = 44100) -> Path:
        p = tmp_path / name
        sf.write(str(p), y, sr)
        return p
    return _make


@pytest.fixture
def mp3_factory(tmp_path, wav_factory):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not on PATH")
    import subprocess

    def _make(name: str, y: np.ndarray, sr: int = 44100) -> Path:
        wav = wav_factory(name + ".src.wav", y, sr)
        out = tmp_path / name
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-b:a", "192k", str(out)], check=True)
        return out
    return _make


def demucs_installed() -> bool:
    return (ROOT / "models" / "demucs" / "955717e8-8726e21a.th").exists()
