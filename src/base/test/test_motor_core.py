import sys, pathlib, json
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from base.motor_core import STOP_COMMAND, motor_command, track_speeds


def test_straight():
    # Waveshare convention: negative raw speed = forward.
    assert track_speeds(0.3, 0.0) == (-0.3, -0.3)


def test_turn_in_place():
    # CCW turn: left track backward (+), right track forward (-).
    left, right = track_speeds(0.0, 1.0)
    assert left > 0 > right


def test_speed_clamped():
    left, right = track_speeds(5.0, 0.0)
    assert left == right == -0.50


def test_eric_json_format():
    cmd = json.loads(motor_command(0.3, -0.3))
    assert cmd == {"T": 1, "L": 0.3, "R": -0.3}


def test_stop_command():
    assert json.loads(STOP_COMMAND) == {"T": 1, "L": 0.0, "R": 0.0}
