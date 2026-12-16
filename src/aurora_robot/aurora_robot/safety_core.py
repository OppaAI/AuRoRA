"""Pure safety logic, no ROS. Unit-tested.

ERIC thresholds: hard stop < 0.30 m, slow < 0.60 m.
Stale or missing sensor data means stop.
"""
from dataclasses import dataclass

STOP_M = 0.30
SLOW_M = 0.60
MAX_SENSOR_AGE_S = 0.5


@dataclass
class Velocity:
    linear_x: float = 0.0
    angular_z: float = 0.0


def gate(cmd: Velocity, nearest_m: float | None,
         sensor_age_s: float) -> Velocity:
    """Return the velocity allowed through the safety gate."""
    if nearest_m is None or sensor_age_s > MAX_SENSOR_AGE_S:
        return Velocity(0.0, 0.0)
    if nearest_m < STOP_M:
        # No forward motion. Allow turning away in place, and reverse.
        return Velocity(min(cmd.linear_x, 0.0), cmd.angular_z)
    if nearest_m < SLOW_M and cmd.linear_x > 0:
        scale = (nearest_m - STOP_M) / (SLOW_M - STOP_M)
        return Velocity(cmd.linear_x * scale, cmd.angular_z)
    return cmd
