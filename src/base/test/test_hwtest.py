import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from base import hwtest
from base.hwtest import ACTIONS, SkipStep, step_mic
from base.hwtest_core import STEPS, STEP_IDS, HwTestReport, parse_result
from base.webui_core import LiveLogWriter


def test_twelve_steps_all_have_actions():
    assert len(STEPS) == 12
    assert STEP_IDS == list(ACTIONS)
    for _id, title, what, _warn in STEPS:
        assert title and what


def test_drive_steps_warn():
    warns = {s[0]: s[3] for s in STEPS}
    for step in ("motors_bench", "teleop", "lidar", "find_master"):
        assert warns[step], step


def test_parse_result():
    assert parse_result("p") == "pass"
    assert parse_result(" FAIL ") == "fail"
    assert parse_result("s") == "skip"
    assert parse_result("maybe") is None
    assert parse_result("") is None


def test_report_render_and_summary():
    report = HwTestReport(date="2026-12-16")
    report.record("tts_piper", "pass", "clear")
    report.record("tts_fish", "skip", "no key")
    report.record("lidar", "fail", "stopped at 0.2m | late")
    assert report.summary() == {
        "pass": 1, "fail": 1, "skip": 1, "not_run": 9}
    text = report.render()
    assert "# AuRoRA hardware test — 2026-12-16" in text
    assert "pass 1 / fail 1 / skip 1 / not run 9" in text
    assert "| 1 | Speaker / TTS (Piper, offline) | pass | clear |" in text
    assert "0.2m / late" in text          # pipes escaped for table
    assert text.count("| not run |") == 9


def test_report_rejects_bad_input():
    report = HwTestReport()
    for args in [("nope", "pass"), ("mic", "maybe")]:
        try:
            report.record(*args)
            raise AssertionError(args)
        except ValueError:
            pass


class _Result:
    def __init__(self, returncode=0, stderr=""):
        self.returncode, self.stderr = returncode, stderr


def test_mic_records_fully_before_playback(tmp_path, monkeypatch):
    events = []
    wav = str(tmp_path / "mic.wav")
    with open(wav, "wb") as f:      # stale file must be deleted first
        f.write(b"stale" * 10000)

    def runner(cmd, timeout=30):
        events.append(cmd[0])
        if cmd[0] == "arecord":
            assert not os.path.exists(wav)   # stale wav gone
            with open(wav, "wb") as f:
                f.write(b"\0" * 96044)
        else:                                 # playback only after
            assert os.path.getsize(wav) == 96044
        return _Result()

    monkeypatch.setattr(hwtest.shutil, "which", lambda _: "/bin/arecord")
    detail = step_mic(runner=runner,
                      sleep=lambda s: events.append(f"sleep{s}"),
                      path=wav)
    assert events == ["sleep1", "arecord", "sleep0.5",
                      os.environ.get("AUDIO_PLAYER", "aplay")]
    assert "96044 bytes, then played" in detail


def test_mic_tiny_recording_never_plays(tmp_path, monkeypatch):
    wav = str(tmp_path / "mic.wav")
    calls = []

    def runner(cmd, timeout=30):
        calls.append(cmd[0])
        with open(wav, "wb") as f:
            f.write(b"\0" * 100)
        return _Result()

    monkeypatch.setattr(hwtest.shutil, "which", lambda _: "/bin/arecord")
    try:
        step_mic(runner=runner, sleep=lambda s: None, path=wav)
        raise AssertionError("expected SkipStep")
    except SkipStep as e:
        assert "too small" in str(e)
    assert calls == ["arecord"]     # playback never attempted


def test_live_log_writer_streams_lines_immediately():
    lines = []
    writer = LiveLogWriter(lines.append)
    writer.write("Recording 3 s — say something now...\n")
    assert lines == ["Recording 3 s — say something now..."]
    writer.write("partial")
    assert len(lines) == 1          # held until newline/flush
    writer.flush()
    assert lines[-1] == "partial"


def test_gain_wav_clips_and_preserves(tmp_path):
    import struct
    import wave
    from base.hwtest import gain_wav
    src = str(tmp_path / "mic.wav")
    with wave.open(src, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(struct.pack("<4h", 100, -100, 10000, -10000))
    assert gain_wav(src, 1.0) == src
    out = gain_wav(src, 8)
    assert out != src
    with wave.open(out, "rb") as w:
        assert w.getframerate() == 16000
        ints = struct.unpack("<4h", w.readframes(4))
    assert ints == (800, -800, 32767, -32768)
