"""Source separation with Demucs (htdemucs), processed in chunks.

The model is loaded once per process and cached. Audio is fed in ~20 s
chunks with a 1 s linear crossfade, so memory use stays flat no matter how
long the file is; only the requested stem is written (mono) to a temp WAV.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from ..paths import get_paths
from .audio import AudioInfo, iter_blocks
from .errors import CancelledError, ModelMissingError

log = logging.getLogger(__name__)

DEMUCS_MODEL_NAME = "htdemucs"
DEMUCS_SIG_FILE = "955717e8-8726e21a.th"
DEMUCS_URL = "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/" + DEMUCS_SIG_FILE
DEMUCS_SHA256 = "8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4"
DEMUCS_YAML = "models: ['955717e8']\n"

STEM_FOR_INSTRUMENT = {"guitar": "other", "bass": "bass", "bass5": "bass"}

CHUNK_S = 20.0
OVERLAP_S = 1.0

_model_lock = threading.Lock()
_model_cache: dict[tuple[str, str], object] = {}


def demucs_repo_dir() -> Path | None:
    p = get_paths().find_model(f"demucs/{DEMUCS_SIG_FILE}")
    return p.parent if p else None


def demucs_available() -> bool:
    return demucs_repo_dir() is not None


def pick_device(requested: str = "auto") -> str:
    import torch

    if requested == "cpu":
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if requested == "cuda":
        log.warning("CUDA requested but not available; using CPU")
    return "cpu"


def load_model(device: str = "auto"):
    """Load (or return the cached) htdemucs model on the chosen device."""
    repo = demucs_repo_dir()
    if repo is None:
        raise ModelMissingError(
            "The Demucs separation model (htdemucs) is not installed. Download it from the "
            "Models menu, or untick 'Separate instrument from mix'.")
    dev = pick_device(device)
    key = (str(repo), dev)
    with _model_lock:
        if key not in _model_cache:
            from demucs.pretrained import get_model

            yaml = repo / f"{DEMUCS_MODEL_NAME}.yaml"
            if not yaml.exists():
                try:
                    yaml.write_text(DEMUCS_YAML)
                except OSError:
                    pass
            log.info("Loading Demucs from %s on %s", repo, dev)
            model = get_model(DEMUCS_MODEL_NAME, repo=repo)
            model.to(dev)
            model.eval()
            _model_cache.clear()  # keep at most one copy in memory
            _model_cache[key] = model
        return _model_cache[key]


def separate_stem(audio: AudioInfo, instrument: str, workdir: Path,
                  progress: Callable[[float], None] | None = None,
                  cancel: Callable[[], bool] | None = None,
                  device: str = "auto") -> Path:
    """Write the instrument's stem (mono, 44.1 kHz) to ``workdir/stem.wav``."""
    import torch
    from demucs.apply import apply_model

    model = load_model(device)
    dev = next(model.parameters()).device if hasattr(model, "parameters") else "cpu"
    stem = STEM_FOR_INSTRUMENT[instrument]
    stem_idx = list(model.sources).index(stem)
    if audio.sr != model.samplerate:
        raise RuntimeError("audio must be resampled to the model rate first")

    # Global normalisation statistics (Demucs normalises by the mix's mono std).
    n, s1, s2 = 0, 0.0, 0.0
    for _, block in iter_blocks(audio.wav_path, 60.0, mono=True):
        b = block[0].astype(np.float64)
        n += b.size
        s1 += b.sum()
        s2 += (b * b).sum()
    mean = s1 / max(n, 1)
    std = float(np.sqrt(max(s2 / max(n, 1) - mean * mean, 1e-12))) or 1.0

    out_path = workdir / "stem.wav"
    ovn = int(OVERLAP_S * audio.sr)
    total = audio.frames
    fade_in = np.linspace(0.0, 1.0, ovn, dtype=np.float32)
    prev_tail: np.ndarray | None = None
    with sf.SoundFile(str(out_path), "w", audio.sr, 1, subtype="FLOAT", format="WAV") as out:
        for start, block in iter_blocks(audio.wav_path, CHUNK_S, OVERLAP_S):
            if cancel and cancel():
                raise CancelledError()
            if block.shape[0] == 1:
                block = np.repeat(block, 2, axis=0)
            x = torch.from_numpy((block - mean) / std).float()[None]
            with torch.no_grad():
                y = apply_model(model, x, shifts=0, split=True, overlap=0.25, progress=False,
                                device=dev, num_workers=0)
            sep = (y[0, stem_idx].mean(dim=0).cpu().numpy() * std).astype(np.float32)
            last = start + block.shape[1] >= total
            if prev_tail is not None:
                k = min(ovn, len(sep), len(prev_tail))
                sep[:k] = prev_tail[:k] * (1 - fade_in[:k]) + sep[:k] * fade_in[:k]
            if last or len(sep) <= ovn:
                out.write(sep)
                prev_tail = None
            else:
                out.write(sep[:-ovn])
                prev_tail = sep[-ovn:]
            if progress:
                progress(min(1.0, (start + block.shape[1]) / total))
        if prev_tail is not None:
            out.write(prev_tail)
    return out_path
