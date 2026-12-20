import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from base.safety_core import Velocity, gate


def test_clear_passes():
    assert gate(Velocity(0.3, 0.1), 2.0, 0.1) == Velocity(0.3, 0.1)


def test_hard_stop_blocks_forward():
    out = gate(Velocity(0.3, 0.5), 0.04, 0.1)
    assert out.linear_x == 0.0 and out.angular_z == 0.5


def test_reverse_allowed_when_close():
    assert gate(Velocity(-0.2, 0.0), 0.04, 0.1).linear_x == -0.2


def test_slow_zone_scales():
    out = gate(Velocity(0.3, 0.0), 0.15, 0.1)
    assert 0.0 < out.linear_x < 0.3


def test_stale_sensor_stops():
    assert gate(Velocity(0.3, 0.5), 2.0, 2.0) == Velocity(0.0, 0.0)


def test_missing_sensor_stops():
    assert gate(Velocity(0.3, 0.5), None, 0.0) == Velocity(0.0, 0.0)


def test_cliff_blocks_forward_but_allows_turn_and_reverse():
    out = gate(Velocity(0.3, 0.5), 2.0, 0.1, cliff=True)
    assert out.linear_x == 0.0 and out.angular_z == 0.5
    assert gate(Velocity(-0.2, 0.0), 2.0, 0.1,
                cliff=True).linear_x == -0.2
    assert gate(Velocity(0.3, 0.0), 2.0, 0.1,
                cliff=False).linear_x == 0.3

import math
from base.safety_core import nearest_in_front_arc

def test_arc_ignores_behind():
    # scan -180..180 step 10deg; wall behind at 0.1, clear front 2.0
    ranges = [0.1 if abs(-180 + 10*i) > 90 else 2.0 for i in range(37)]
    assert nearest_in_front_arc(ranges, math.radians(-180),
                                math.radians(10)) == 2.0

def test_arc_catches_front_and_wraps():
    ranges = [2.0]*36; ranges[35] = 0.2  # 350deg = -10deg, front
    assert nearest_in_front_arc(ranges, 0.0, math.radians(10)) == 0.2

def test_arc_ignores_invalid():
    ranges = [0.0, float("inf"), float("nan"), 0.05]
    assert nearest_in_front_arc(ranges, 0.0, math.radians(10),
                                range_min=0.1, range_max=8.0) is None
