import json

from base.reasoner_core import validate_chat
from base.webui_core import (ChatLog, DriveDeadman, FaceTracker,
                             TestRunner, chat_context, drive_command,
                             route)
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
    assert len(t.steps()) == 13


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


def test_autonomous_start_stop_and_detections_status():
    sent = []
    ui = WebUi(publish=lambda t, v: sent.append((t, v)))
    assert ui.status_json()["autonomous"] is False
    assert ui.autonomous({"on": True}) == {"autonomous": True}
    assert ("find_master", True) in sent
    assert ui.status_json()["autonomous"] is True
    out = ui.autonomous({"on": False})
    assert out == {"autonomous": False}
    assert sent[-2:] == [("find_master", False),
                         ("cmd_vel_raw", (0.0, 0.0))]
    ui.on_person(json.dumps({"detections": [
        {"label": "person", "confidence": 0.88,
         "distance_m": 2.0, "bearing_deg": -15.0}]}))
    dets = ui.status_json()["detections"]
    assert dets == [{"label": "person", "confidence": 0.88,
                     "distance_m": 2.0, "bearing_deg": -15.0}]
    ui.on_status("find_master_state", "WANDER")
    assert ui.status_json()["autonomous"] is True
    ui.on_status("find_master_state", "IDLE")
    assert ui.status_json()["autonomous"] is False


def test_routes_and_pages_offline():
    assert route("/") == "index" and route("/tests") == "tests"
    assert route("/drive") == "drive"
    assert route("/face") == "face"
    assert route("/face.mjpg") == "face_mjpg"
    assert route("/face.jpg") == "face_jpg"
    assert route("/camera.mjpg?src=oak") == "camera"
    assert route("/api/autonomous") == "autonomous"
    assert route("/nope") is None
    for page in PAGES.values():
        assert "http://" not in page and "https://" not in page
    assert "camera.mjpg" in PAGES["drive"]
    assert "/api/autonomous" in PAGES["drive"]
    assert "/face.jpg" in PAGES["face"]
    assert "/face" in PAGES["index"]


def test_face_tracker_state_mapping():
    now = [100.0]
    face = FaceTracker(clock=lambda: now[0])
    assert face.state_label() == "IDLE"
    face.on_status("nearest_obstacle_m", 0.3)
    assert face.state_label() == "ALERT"
    face.on_status("nearest_obstacle_m", 2.0)
    face.on_person("master")
    assert face.state_label() == "EXCITED"
    face.on_person("none")
    face.on_cmd_vel(0.2, 0.0)
    assert face.state_label() == "MOVING"
    face.on_cmd_vel(0.0, 0.0)
    face.on_status("speaking", True)
    assert face.state_label() == "SPEAKING"
    face.on_status("speaking", False)
    face.on_thinking()
    assert face.state_label() == "THINKING"
    face.on_reply("hi")
    assert face.state_label() == "IDLE"


def test_face_tracker_volume_lips_and_render():
    now = [100.0]
    face = FaceTracker(clock=lambda: now[0])
    assert face.mouth_open() is None          # not speaking
    face.on_status("speaking", True)
    assert face.mouth_open() is None          # no level: fake flap
    face.on_rms(0.3)
    level = face.mouth_open()
    assert level is not None and level > 0    # volume lips
    now[0] += 1.0                             # RMS stale again
    assert face.mouth_open() is None
    jpeg = face.render_jpeg()
    if jpeg is not None:                      # PIL present on robot
        assert jpeg[:2] == b"\xff\xd8"        # JPEG magic
        assert len(jpeg) > 1000


def test_webui_face_state_in_status_json():
    ui = WebUi()
    assert ui.status_json()["face_state"] == "IDLE"
    ui.on_status("speaking", True)
    ui.on_rms(0.2)
    assert ui.status_json()["face_state"] == "SPEAKING"
    assert ui.face_jpeg()[:2] == b"\xff\xd8"


def test_face_frames_change_over_time():
    # Static-face regression: renders at different times must differ
    # (blink/gaze/bounce/expression rotation) even IDLE, no topics.
    now = [1000.0]
    face = FaceTracker(clock=lambda: now[0])
    frames = set()
    for dt in (0.0, 0.5, 1.5, 3.0, 6.5, 13.0):
        now[0] = 1000.0 + dt
        jpeg = face.render_jpeg()
        assert jpeg[:2] == b"\xff\xd8"
        frames.add(jpeg)
    assert len(frames) >= 3


def test_face_alert_animates_and_stale_obstacle_clears():
    now = [100.0]
    face = FaceTracker(clock=lambda: now[0])
    face.on_status("sensors_fresh", True)
    face.on_status("nearest_obstacle_m", 0.3)
    assert face.state_label() == "ALERT"
    frames = set()
    for dt in (0.0, 0.3, 0.6, 1.0):
        now[0] = 100.0 + dt
        face.on_status("nearest_obstacle_m", 0.3)
        frames.add(face.render_jpeg())
    assert len(frames) >= 3          # ALERT face moves, not static
    # Stale scan: republished nearest must not hold ALERT.
    face.on_status("sensors_fresh", False)
    face.on_status("nearest_obstacle_m", 0.3)
    assert face.state_label() != "ALERT"
    # Fresh again -> ALERT returns; topic stops -> expires.
    face.on_status("sensors_fresh", True)
    face.on_status("nearest_obstacle_m", 0.3)
    assert face.state_label() == "ALERT"
    now[0] += 3.0
    assert face.state_label() != "ALERT"
