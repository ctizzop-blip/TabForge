import subprocess
import sys

from conftest import make_sequence
from tabforge.cli import main


def test_cli_txt_and_all_formats(wav_factory, tmp_path, capsys):
    src = wav_factory("in.wav", make_sequence([([p], 1) for p in [28, 33, 38, 43]], gain=0.3))
    outs = [tmp_path / f"out.{e}" for e in ("txt", "mid", "musicxml", "gp5")]
    args = [str(src), "--instrument", "bass", "--tuning", "EADG", "--no-separation", "-q"]
    for o in outs:
        args += ["-o", str(o)]
    assert main(args) == 0
    for o in outs:
        assert o.exists() and o.stat().st_size > 0
    assert "G|" in outs[0].read_text(encoding="utf-8")


def test_cli_stdout(wav_factory, capsys):
    src = wav_factory("in2.wav", make_sequence([([p], 1) for p in [40, 45]], gain=0.2))
    assert main([str(src), "--no-separation", "-q", "--capo", "0", "--bpm", "100", "--time-sig", "3/4"]) == 0
    out = capsys.readouterr().out
    assert "Tempo: 100 BPM" in out and "Time: 3/4" in out


def test_cli_errors(tmp_path, capsys):
    bad = tmp_path / "x.ogg"
    bad.write_bytes(b"OggS")
    assert main([str(bad), "--no-separation", "-q"]) == 1
    assert "not supported" in capsys.readouterr().err
    good = tmp_path / "y.wav"
    good.write_bytes(b"RIFF\0\0\0\0WAVE")
    assert main([str(good), "--tuning", "Q Z X", "-q"]) == 2


def test_module_entry_point_help():
    r = subprocess.run([sys.executable, "-m", "tabforge", "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "--instrument" in r.stdout


def test_entry_point_dispatch():
    from tabforge.__main__ import wants_cli

    assert not wants_cli([])
    assert not wants_cli(["song.mp3"])  # "Open with TabForge" -> GUI
    assert not wants_cli(["--portable-root", "/media/usb", "song.wav"])
    assert wants_cli(["song.mp3", "--instrument", "bass", "--tuning", "EADG", "-o", "out.txt"])
    assert wants_cli(["cli", "song.mp3"])
    assert wants_cli(["--help"])
    assert wants_cli(["song.mp3", "--output=x.txt"])
