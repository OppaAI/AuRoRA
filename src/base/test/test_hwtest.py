import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from base.hwtest import ACTIONS
from base.hwtest_core import STEPS, STEP_IDS, HwTestReport, parse_result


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
