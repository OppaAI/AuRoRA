import json

from base.reasoner_core import validate_chat
from base.webui_core import (ChatLog, DriveDeadman, TestRunner,
                             chat_context, drive_command, route)
from base.webui_node import WebUi
from base.webui_pages import PAGES


def test_drive_mapping_and_caps():
    assert drive_command("forward", 0.2) == (0.2, 0.0)
    assert drive_command("back", 9) == (-0.4, 0.0)       # turbo cap
    lin, ang = drive_command("left", 0.4)
    assert lin == 0.0 and ang == 0.5
    assert drive_command(linear=9, angular=-9) == (0.4, -0.5)
    assert drive_command("bogus", 0.2) == (0.0, 0.0)


def test_deadman_heartbeat_expiry_zero_once():
    now = [0.0]
    d = DriveDeadman(timeout=0.5, clock=lambda: now[0])
    d.heartbeat(0.2, 0.0)
    assert d.current() == (0.2, 0.0, True)
    now[0] = 0.6
    assert d.current() == (0.0, 0.0, True)    # publish zero once
    assert d.current() == (0.0, 0.0, False)
    d.heartbeat(0.2, 0.0)
    d.stop()
    assert d.current() == (0.0, 0.0, True)


def test_test_runner_bench_confirm_and_report():
    t = TestRunner(date="2026-12-16")
    assert "confirm" in t.begin("motors_bench")
    assert t.begin("motors_bench", confirm=True) is None
    assert "already running" in t.begin("mic")
    t.finish("motors_bench", "done", "ok")
    assert t.record("motors_bench", "p", "spun") is None
    assert t.record("mic", "bogus") is not None
    assert t.summary()["pass"] == 1
    assert "Motors bench" in t.render_report()
    assert len(t.steps()) == 12


def test_chat_log_and_context_no_velocity():
    log = ChatLog(cap=2)
    for i in range(3):
        log.add("me", f"m{i}")
    assert [m["text"] for m in log.list()] == ["m1", "m2"]
    ctx = chat_context("hello", frame_b64="abc")
    assert ctx["task"] == "chat" and ctx["frame"] == "abc"
    assert "velocity" not in json.dumps(ctx)


def test_validate_chat_rejects_velocity():
    assert validate_chat("hi master")["reply"] == "hi master"
    assert validate_chat({"reply": "yo"})["reply"] == "yo"
    bad = validate_chat({"reply": "x", "cmd_vel": 1})
    assert bad["reply"] == "" and "velocity" in bad["reason"]


def test_webui_actions_publish_safe_topics_only():
    sent = []
    ui = WebUi(publish=lambda t, v: sent.append((t, v)))
    ui.drive({"direction": "forward", "speed": 0.2})
    ui.pantilt({"pan": 999, "tilt": -999})
    ui.chat_send({"text": "hello"})
    topics = [t for t, _ in sent]
    assert topics == ["cmd_vel_raw", "pantilt_cmd", "reasoner_context"]
    assert "cmd_vel_safe" not in topics and "esp32_cmd" not in topics
    assert sent[1][1] == (90.0, -90.0)
    ui.on_suggestion(json.dumps({"action": "chat", "reply": "hi"}))
    assert sent[-1] == ("say", "hi")
    ui.on_heard("come here")
    assert ui.chat.list()[-1]["who"] == "heard"
    ui.stop()
    assert sent[-1] == ("cmd_vel_raw", (0.0, 0.0))


def test_routes_and_pages_offline():
    assert route("/") == "index" and route("/tests") == "tests"
    assert route("/drive") == "drive"
    assert route("/camera.mjpg?src=oak") == "camera"
    assert route("/nope") is None
    for page in PAGES.values():
        assert "http://" not in page and "https://" not in page
    assert "camera.mjpg" in PAGES["drive"]
