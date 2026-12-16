import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from aurora_robot.safety_core import Velocity, gate


def test_clear_passes():
    assert gate(Velocity(0.3, 0.1), 2.0, 0.1) == Velocity(0.3, 0.1)


def test_hard_stop_blocks_forward():
    out = gate(Velocity(0.3, 0.5), 0.2, 0.1)
    assert out.linear_x == 0.0 and out.angular_z == 0.5


def test_reverse_allowed_when_close():
    assert gate(Velocity(-0.2, 0.0), 0.2, 0.1).linear_x == -0.2


def test_slow_zone_scales():
    out = gate(Velocity(0.3, 0.0), 0.45, 0.1)
    assert 0.0 < out.linear_x < 0.3


def test_stale_sensor_stops():
    assert gate(Velocity(0.3, 0.5), 2.0, 2.0) == Velocity(0.0, 0.0)


def test_missing_sensor_stops():
    assert gate(Velocity(0.3, 0.5), None, 0.0) == Velocity(0.0, 0.0)
