import json
from base.motor_core import forwardable_esp32_cmd
from base.pantilt_core import (clamp_pantilt, joy_step, pantilt_command,
                               sweep_sequence)

def test_clamp_eric_range():
    assert clamp_pantilt(120, -120) == (90, -90)
    assert clamp_pantilt(10.4, -5.6) == (10, -6)

def test_command_matches_eric_format():
    data = json.loads(pantilt_command(-60, 10))
    assert data == {"T": 133, "X": -60, "Y": 10, "SPD": 50, "ACC": 10}
    assert pantilt_command(999, 0).endswith(b"\n")
    assert json.loads(pantilt_command(999, 0))["X"] == 90

def test_sweep_centre_left_centre_right_centre():
    seq = sweep_sequence(60, 0, 1.5)
    assert [(p, t) for p, t, d in seq] == [
        (0, 0), (-60, 0), (0, 0), (60, 0), (0, 0)]
    assert all(d == 1.5 for _, _, d in seq)
    assert sweep_sequence(999)[1][0] == -90

def test_joy_step_deadzone_and_clamp():
    assert joy_step(0, 0, 0.1, -0.1) == (0, 0)
    assert joy_step(0, 0, 1.0, 1.0) == (5, 5)
    assert joy_step(88, -88, 1.0, -1.0) == (90, -90)

def test_motor_bridge_forwarding_allowlist():
    ok = forwardable_esp32_cmd('{"T":133,"X":10,"Y":0,"SPD":50,"ACC":10}')
    assert json.loads(ok)["T"] == 133
    # Motors must never bypass safety through esp32_cmd.
    assert forwardable_esp32_cmd('{"T":1,"L":0.5,"R":0.5}') is None
    assert forwardable_esp32_cmd("not json") is None
    assert forwardable_esp32_cmd('[133]') is None
