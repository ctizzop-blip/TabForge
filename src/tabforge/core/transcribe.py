"""Pitch transcription.

* basic-pitch (Spotify), run directly on its bundled ONNX model with
  onnxruntime, so TensorFlow is never needed. Polyphonic: used for guitar,
  and as the alternative method for bass.
* librosa.pyin + onset detection: monophonic, used for bass by default.
  It also reports legato transitions and glides used for h/p and slide marks.

Both run in chunks and check the cancel callback between chunks.
"""

from __future__ import annotations

import importlib.util
import logging
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from ..paths import get_paths
from .errors import CancelledError, ModelMissingError
from .types import NoteEvent

log = logging.getLogger(__name__)

Progress = Callable[[float], None] | None
Cancel = Callable[[], bool] | None

# --------------------------------------------------------------------------- basic-pitch
BP_SR = 22050
BP_FFT_HOP = 256
BP_N_SAMPLES = BP_SR * 2 - BP_FFT_HOP  # 43844, model input length
BP_OVERLAP_FRAMES = 30
BP_FPS = BP_SR / BP_FFT_HOP
BP_BATCH = 8

_ort_lock = threading.Lock()
_ort_session = None


def basic_pitch_model_path() -> Path:
    p = get_paths().find_model("basic_pitch/nmp.onnx")
    if p:
        return p
    spec = importlib.util.find_spec("basic_pitch")
    if spec and spec.origin:
        cand = Path(spec.origin).parent / "saved_models" / "icassp_2022" / "nmp.onnx"
        if cand.exists():
            return cand
    raise ModelMissingError("The basic-pitch ONNX model (nmp.onnx) was not found.")


def _session():
    global _ort_session
    with _ort_lock:
        if _ort_session is None:
            import onnxruntime as ort

            providers = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider")
                         if p in ort.get_available_providers()]
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            path = basic_pitch_model_path()
            log.info("Loading basic-pitch ONNX model %s (%s)", path, providers)
            _ort_session = ort.InferenceSession(str(path), sess_options=opts, providers=providers)
        return _ort_session


def _note_creation():
    """Import basic_pitch.note_creation quietly (its __init__ logs missing TF etc.)."""
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.ERROR)
    try:
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import basic_pitch.note_creation as nc
    finally:
        root.setLevel(old)
    return nc


def basic_pitch_raw(y: np.ndarray, progress: Progress = None, cancel: Cancel = None) -> dict[str, np.ndarray]:
    """Run the ONNX model over mono 22.05 kHz audio; returns note/onset/contour matrices."""
    sess = _session()
    overlap_len = BP_OVERLAP_FRAMES * BP_FFT_HOP
    hop = BP_N_SAMPLES - overlap_len
    orig_len = len(y)
    audio = np.concatenate([np.zeros(overlap_len // 2, np.float32), y.astype(np.float32)])
    starts = list(range(0, len(audio), hop)) or [0]
    outs: dict[str, list[np.ndarray]] = {"note": [], "onset": [], "contour": []}
    names = ["StatefulPartitionedCall:1", "StatefulPartitionedCall:2", "StatefulPartitionedCall:0"]
    for b in range(0, len(starts), BP_BATCH):
        if cancel and cancel():
            raise CancelledError()
        batch = []
        for s in starts[b:b + BP_BATCH]:
            w = audio[s:s + BP_N_SAMPLES]
            if len(w) < BP_N_SAMPLES:
                w = np.pad(w, (0, BP_N_SAMPLES - len(w)))
            batch.append(w)
        x = np.stack(batch)[:, :, None].astype(np.float32)
        res = sess.run(names, {"serving_default_input_2:0": x})
        for k, v in zip(("note", "onset", "contour"), res):
            outs[k].append(v)
        if progress:
            progress(min(1.0, (b + BP_BATCH) / len(starts)))
    n_olap = BP_OVERLAP_FRAMES // 2
    n_frames = int(np.floor(orig_len * (BP_FPS / BP_SR)))
    result = {}
    for k, parts in outs.items():
        arr = np.concatenate(parts, axis=0)[:, n_olap:-n_olap, :]
        result[k] = arr.reshape(-1, arr.shape[-1])[:n_frames]
    return result


def basic_pitch_notes(y: np.ndarray, *, fmin: float | None = None, fmax: float | None = None,
                      onset_threshold: float = 0.5, frame_threshold: float = 0.3,
                      min_note_ms: float = 60.0, progress: Progress = None,
                      cancel: Cancel = None) -> list[NoteEvent]:
    out = basic_pitch_raw(y, progress, cancel)
    nc = _note_creation()
    min_len = max(1, int(round(min_note_ms / 1000 * BP_FPS)))
    est = nc.output_to_notes_polyphonic(
        out["note"], out["onset"], onset_thresh=onset_threshold, frame_thresh=frame_threshold,
        infer_onsets=True, min_note_len=min_len, min_freq=fmin, max_freq=fmax, melodia_trick=True)
    times = nc.model_frames_to_time(out["note"].shape[0])
    onset = out["onset"]
    est = sorted(est, key=lambda e: (e[0], e[2]))
    events: list[NoteEvent] = []
    ends_by_frame: list[tuple[int, int]] = []  # (end_frame, pitch) of earlier notes
    for start_f, end_f, pitch, amp in [(int(a), int(b), int(c), float(d)) for a, b, c, d in est]:
        p_idx = pitch - 21
        on_strength = float(onset[max(0, start_f - 1):start_f + 2, p_idx].max()) if 0 <= p_idx < 88 else 1.0
        # Legato: a neighbouring pitch ended right here and this note has a weak attack.
        legato = on_strength < 0.35 and any(
            abs(e - start_f) <= 2 and 0 < abs(p - pitch) <= 5 for e, p in ends_by_frame[-6:])
        conf = float(np.clip(0.5 * amp + 0.5 * max(on_strength, amp), 0.0, 1.0))
        events.append(NoteEvent(float(times[start_f]), float(times[min(end_f, len(times) - 1)]), pitch,
                                conf, amplitude=float(np.clip(amp, 0, 1)), legato=legato))
        ends_by_frame.append((end_f, pitch))
    events = refine_with_onsets(events, y, BP_SR)
    return suppress_overtones(events)


# --------------------------------------------------------------------------- pyin (bass)
PYIN_HOP = 512
PYIN_CHUNK_S = 30.0
PYIN_PAD_S = 0.5


def pyin_notes(y: np.ndarray, sr: int, *, fmin: float = 30.0, fmax: float = 450.0,
               min_note_ms: float = 70.0, progress: Progress = None, cancel: Cancel = None) -> list[NoteEvent]:
    """Monophonic transcription: pYIN f0 track, segmented by onsets, gaps and pitch changes."""
    import librosa

    frame_length = 4096 if fmin < 45 else 2048
    n_total = int(np.ceil(len(y) / PYIN_HOP)) + 1
    f0 = np.full(n_total, np.nan)
    vprob = np.zeros(n_total)
    chunk = int(PYIN_CHUNK_S * sr) // PYIN_HOP * PYIN_HOP
    pad = int(PYIN_PAD_S * sr) // PYIN_HOP * PYIN_HOP
    for s in range(0, max(len(y), 1), chunk):
        if cancel and cancel():
            raise CancelledError()
        a = max(0, s - pad)
        seg = y[a:min(len(y), s + chunk + pad)]
        if len(seg) < frame_length:
            seg = np.pad(seg, (0, frame_length - len(seg)))
        f, _, vp = librosa.pyin(seg, fmin=fmin, fmax=fmax, sr=sr, frame_length=frame_length,
                                hop_length=PYIN_HOP, center=True, fill_na=np.nan)
        off = (s - a) // PYIN_HOP
        n_keep = min(chunk // PYIN_HOP, n_total - s // PYIN_HOP, len(f) - off)
        f0[s // PYIN_HOP: s // PYIN_HOP + n_keep] = f[off:off + n_keep]
        vprob[s // PYIN_HOP: s // PYIN_HOP + n_keep] = vp[off:off + n_keep]
        if progress:
            progress(min(1.0, (s + chunk) / max(len(y), 1)) * 0.9)

    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=PYIN_HOP, center=True)[0]
    rms = np.pad(rms, (0, max(0, n_total - len(rms))))[:n_total]
    rms_norm = rms / (np.percentile(rms, 99) + 1e-9)
    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=PYIN_HOP)
    onset_frames = set(int(o) for o in librosa.onset.onset_detect(
        onset_envelope=onset_env, sr=sr, hop_length=PYIN_HOP, backtrack=False, units="frames"))
    if progress:
        progress(0.95)
    return _segment_f0(f0, vprob, rms_norm, onset_frames, sr, min_note_ms)


def _segment_f0(f0: np.ndarray, vprob: np.ndarray, level: np.ndarray, onsets: set[int], sr: int,
                min_note_ms: float) -> list[NoteEvent]:
    from scipy.ndimage import median_filter

    hop_t = PYIN_HOP / sr
    voiced = np.isfinite(f0) & (vprob > 0.1) & (level > 0.02)
    midi = np.full_like(f0, np.nan)
    midi[voiced] = 69 + 12 * np.log2(f0[voiced] / 440.0)
    filled = np.where(voiced, midi, 0.0)
    smooth = median_filter(filled, size=5, mode="nearest")
    rounded = np.where(voiced, np.round(smooth), -1).astype(int)
    min_frames = max(2, int(round(min_note_ms / 1000 / hop_t)))

    # boundaries: voicing changes, stable pitch changes, onsets inside a voiced run
    segments: list[tuple[int, int, str]] = []  # (start, end_exclusive, cause)
    n = len(f0)
    i = 0
    while i < n:
        if not voiced[i]:
            i += 1
            continue
        start, cause = i, "attack"
        j = i + 1
        while j < n and voiced[j]:
            pitch_change = rounded[j] != rounded[start] and np.all(rounded[j:j + 3] == rounded[j]) \
                and j + 2 < n
            if pitch_change or (j in onsets and j - start >= min_frames):
                segments.append((start, j, cause))
                start = j
                cause = "pitch" if pitch_change and j not in onsets and not _near(onsets, j, 2) else "attack"
            j += 1
        segments.append((start, j, cause))
        i = j
    # merge into note events
    events: list[NoteEvent] = []
    for k, (a, b, cause) in enumerate(segments):
        if b - a < min_frames:
            continue
        seg = midi[a:b]
        seg = seg[np.isfinite(seg)]
        if not len(seg):
            continue
        pitch = int(np.round(np.median(seg)))
        stability = float(np.mean(np.abs(seg - pitch) < 0.5))
        conf = float(np.clip(np.mean(vprob[a:b]) * (0.4 + 0.6 * stability), 0, 1))
        legato = cause == "pitch" and bool(events) and abs(events[-1].end - a * hop_t) < 2.5 * hop_t
        glide = False
        if legato:
            prev_pitch = events[-1].pitch
            w = midi[max(0, a - 6):a + 6]
            w = w[np.isfinite(w)]
            lo, hi = sorted((prev_pitch, pitch))
            glide = hi - lo >= 2 and int(np.sum((w > lo + 0.6) & (w < hi - 0.6))) >= 2
        events.append(NoteEvent(a * hop_t, b * hop_t, pitch, conf,
                                amplitude=float(np.clip(np.mean(level[a:b]), 0, 1)),
                                legato=legato, glide=glide))
    return events


def _near(onsets: set[int], j: int, tol: int) -> bool:
    return any((j + d) in onsets for d in range(-tol, tol + 1))


# --------------------------------------------------------------------------- cleanup
SNAP_TOLERANCE = 0.1  # seconds
ADJACENT_S = 0.06
FRAGMENT_S = 0.15


def refine_with_onsets(notes: list[NoteEvent], y: np.ndarray, sr: int) -> list[NoteEvent]:
    """Snap note starts to nearby audio onsets and repair fragmented notes.

    * a start within SNAP_TOLERANCE of a detected onset moves onto it;
    * a same-pitch note that begins where the previous one ends, without an
      onset of its own, is a continuation and is merged into it;
    * a short unsnapped fragment followed directly by a snapped note of the
      same pitch is an early "pre-onset" artefact and is dropped.
    """
    import librosa

    if not notes or len(y) < sr // 10:
        return notes
    onsets = librosa.onset.onset_detect(y=y, sr=sr, hop_length=256, units="time", backtrack=False)
    snapped: dict[int, bool] = {}
    for n in notes:
        ok = False
        if len(onsets):
            i = int(np.argmin(np.abs(onsets - n.start)))
            if abs(onsets[i] - n.start) <= SNAP_TOLERANCE:
                n.start, ok = float(onsets[i]), True
        if n.end <= n.start:
            n.end = n.start + 0.05
        snapped[id(n)] = ok
    out: list[NoteEvent] = []
    last: dict[int, NoteEvent] = {}
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        prev = last.get(n.pitch)
        if prev is not None and n.start <= prev.end + ADJACENT_S:
            short_weak = n.end - n.start < FRAGMENT_S and n.confidence < 0.5
            if not snapped[id(n)] or abs(n.start - prev.start) < 1e-6 or short_weak:
                prev.end = max(prev.end, n.end)  # continuation
                prev.confidence = max(prev.confidence, n.confidence)
                continue
            if not snapped[id(prev)] and prev.end - prev.start < FRAGMENT_S:
                out.remove(prev)  # pre-onset fragment
        out.append(n)
        last[n.pitch] = n
    return out


HARMONIC_INTERVALS = (12, 19, 24, 28, 31, 34, 36)  # 2nd..8th partials, in semitones


def suppress_overtones(notes: list[NoteEvent], ratio: float = 1.25, slack: float = 0.07) -> list[NoteEvent]:
    """Drop notes that look like overtones of a louder note sounding at the same time.

    A note is removed only if it starts while a note a harmonic interval below it
    is sounding, and that lower note is at least ``ratio`` times louder. Genuine
    octave doublings in chords are usually similar in level and survive.
    """
    kept = []
    by_start = sorted(notes, key=lambda n: n.start)
    for n in by_start:
        is_overtone = False
        for m in by_start:
            if m.start > n.start + slack:
                break
            if m is n or (n.pitch - m.pitch) not in HARMONIC_INTERVALS:
                continue
            if m.start - slack <= n.start <= m.end and m.amplitude >= n.amplitude * ratio:
                is_overtone = True
                break
        if not is_overtone:
            kept.append(n)
    return kept
