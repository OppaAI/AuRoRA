"""Pure safety logic, no ROS. Unit-tested.

Thresholds (tuned 2026-12-20: user wants the robot to move right
up to objects): hard stop < 0.05 m, slow < 0.25 m. Turning and
reverse always pass; stale or missing sensor data means stop.
"""
import math
from dataclasses import dataclass

STOP_M = 0.05
SLOW_M = 0.25
MAX_SENSOR_AGE_S = 0.5


@dataclass
class Velocity:
    linear_x: float = 0.0
    angular_z: float = 0.0


def gate(cmd: Velocity, nearest_m: float | None,
         sensor_age_s: float, cliff=False) -> Velocity:
    """Return the velocity allowed through the safety gate.

    cliff=True (a drop/stair edge from oak_node) blocks forward
    motion like a hard obstacle stop, but turning and reverse are
    still allowed so the robot can back away.
    """
    if cliff:
        return Velocity(min(cmd.linear_x, 0.0), cmd.angular_z)
    if nearest_m is None or sensor_age_s > MAX_SENSOR_AGE_S:
        return Velocity(0.0, 0.0)
    if nearest_m < STOP_M:
        # No forward motion. Allow turning away in place, and reverse.
        return Velocity(min(cmd.linear_x, 0.0), cmd.angular_z)
    if nearest_m < SLOW_M and cmd.linear_x > 0:
        scale = (nearest_m - STOP_M) / (SLOW_M - STOP_M)
        return Velocity(cmd.linear_x * scale, cmd.angular_z)
    return cmd


FRONT_ARC_HALF_RAD = math.radians(45.0)


def nearest_in_front_arc(ranges, angle_min, angle_increment,
                         range_min=0.0, range_max=float("inf"),
                         half_arc_rad=FRONT_ARC_HALF_RAD):
    """Nearest valid range within +/-half_arc of straight ahead (angle 0).

    Ranges behind/beside the robot must not stop forward motion.
    Invalid readings (0, inf, nan, outside sensor range) are ignored.
    Returns None when the arc has no valid reading.
    """
    best = None
    for i, r in enumerate(ranges):
        if r is None or not math.isfinite(r):
            continue
        if r < range_min or r > range_max or r <= 0:
            continue
        angle = angle_min + i * angle_increment
        # Normalize to [-pi, pi] so 350deg counts as -10deg (front).
        angle = (angle + math.pi) % (2 * math.pi) - math.pi
        if abs(angle) > half_arc_rad:
            continue
        if best is None or r < best:
            best = r
    return best
