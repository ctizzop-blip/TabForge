import numpy as np
import pytest
import soundfile as sf

from tabforge.core import audio
from tabforge.core.errors import UnsupportedFileError


@pytest.mark.parametrize("name,content,msg", [
    ("song.flac", b"fLaC....", "not supported"),
    ("song.ogg", b"OggS....", "not supported"),
    ("notes", b"abcd", "not supported"),
    ("fake.wav", b"ID3\x03 not a wav file", "not a WAV"),
    ("fake.mp3", b"RIFF....WAVEfmt ", "does not look like an MP3"),
    ("empty.wav", b"", "empty"),
])
def test_rejects_unsupported(tmp_path, name, content, msg):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(UnsupportedFileError, match=msg):
        audio.check_supported(p)


def test_rejects_missing_and_folder(tmp_path):
    with pytest.raises(UnsupportedFileError, match="not found"):
        audio.check_supported(tmp_path / "nope.wav")
    d = tmp_path / "dir.wav"
    d.mkdir()
    with pytest.raises(UnsupportedFileError, match="folder"):
        audio.check_supported(d)


def test_uppercase_extension_accepted(wav_factory):
    p = wav_factory("LOUD.WAV", np.zeros(4410))
    assert audio.check_supported(p) == p


@pytest.mark.parametrize("sr,channels", [(44100, 1), (48000, 2), (22050, 2)])
def test_prepare_wav_normalizes(tmp_path, wav_factory, sr, channels, monkeypatch):
    t = np.arange(sr) / sr
    y = 0.3 * np.sin(2 * np.pi * 440 * t)
    data = np.stack([y] * channels, axis=1) if channels > 1 else y
    src = wav_factory(f"x{sr}.wav", data, sr)
    for use_ffmpeg in (True, False):
        if not use_ffmpeg:
            monkeypatch.setattr(audio, "find_ffmpeg", lambda: None)
        info = audio.prepare_audio(src, tmp_path / f"w{sr}{use_ffmpeg}")
        assert info.sr == audio.WORK_SR
        assert abs(info.duration - 1.0) < 0.01
        mono = audio.read_mono(info.wav_path, 22050)
        assert abs(len(mono) - 22050) < 50
        spec = np.abs(np.fft.rfft(mono))
        assert abs(np.argmax(spec) * 22050 / len(mono) - 440) < 3


def test_prepare_mp3(tmp_path, mp3_factory):
    sr = 44100
    t = np.arange(2 * sr) / sr
    src = mp3_factory("tone.mp3", 0.3 * np.sin(2 * np.pi * 220 * t), sr)
    info = audio.prepare_audio(src, tmp_path / "w")
    assert abs(info.duration - 2.0) < 0.1


def test_mp3_without_ffmpeg_uses_libsndfile(tmp_path, mp3_factory, monkeypatch):
    sr = 44100
    t = np.arange(sr) / sr
    src = mp3_factory("tone2.mp3", 0.3 * np.sin(2 * np.pi * 220 * t), sr)
    monkeypatch.setattr(audio, "find_ffmpeg", lambda: None)
    info = audio.prepare_audio(src, tmp_path / "w")
    assert abs(info.duration - 1.0) < 0.1


def test_corrupt_mp3_gives_clear_error(tmp_path):
    from tabforge.core.errors import TabForgeError

    p = tmp_path / "bad.mp3"
    p.write_bytes(b"ID3" + b"\x00" * 200)
    with pytest.raises(TabForgeError):
        audio.prepare_audio(p, tmp_path / "w")


def test_iter_blocks_overlap(tmp_path, wav_factory):
    p = wav_factory("b.wav", np.arange(44100 * 3, dtype=float) / (44100 * 3))
    blocks = list(audio.iter_blocks(p, 1.0, 0.25))
    assert blocks[0][0] == 0 and blocks[1][0] == int(0.75 * 44100)
    assert blocks[-1][0] + blocks[-1][1].shape[1] == 44100 * 3
