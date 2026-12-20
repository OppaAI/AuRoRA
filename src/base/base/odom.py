"""ERIC ESP32 odometry: parse T=1001 wheel feedback and integrate pose.

The Waveshare UGV ESP32 reports left/right track speeds in m/s as
newline-delimited JSON:

    {"T":1001,"L":speed_l,"R":speed_r,...}

On this hardware negative speed is forward, so ODOM_SIGN=-1 converts
raw feedback to the ROS convention (positive x forward, positive yaw
counter-clockwise). The integrator is pure and unit-tested; MotorBridge
owns the UART, parses lines, and publishes nav_msgs/Odometry plus the
odom -> base_link transform.
"""
import json
import math
import time
from dataclasses import dataclass

WHEEL_BASE_M = 0.30
ODOM_SIGN = -1


@dataclass
class Odom:
    left_m_s: float = 0.0
    right_m_s: float = 0.0
    raw: dict | None = None


def parse_odom(line: bytes | str) -> Odom | None:
    try:
        d = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(d, dict) or d.get("T") != 1001:
        return None

    def pick(*keys):
        for k in keys:
            if isinstance(d.get(k), (int, float)):
                return float(d[k])
        return 0.0

    return Odom(pick("L", "left", "vl"), pick("R", "right", "vr"), d)


@dataclass
class Pose:
    x: float = 0.0
    y: float = 0.0
    theta: float = 0.0
    linear: float = 0.0
    angular: float = 0.0


class OdomIntegrator:
    """Differential-drive dead reckoning from wheel speeds."""

    def __init__(self, wheel_base_m: float = WHEEL_BASE_M,
                 odom_sign: float = ODOM_SIGN):
        self.wheel_base_m = float(wheel_base_m)
        self.odom_sign = float(odom_sign)
        self.pose = Pose()
        self._last_time: float | None = None

    def reset(self) -> Pose:
        self.pose = Pose()
        self._last_time = None
        return self.pose

    def update(self, left_m_s: float, right_m_s: float,
               now: float | None = None) -> Pose:
        now = time.monotonic() if now is None else float(now)
        left = float(left_m_s) * self.odom_sign
        right = float(right_m_s) * self.odom_sign
        linear = (left + right) / 2.0
        angular = (right - left) / self.wheel_base_m

        if self._last_time is not None:
            dt = now - self._last_time
            if 0.0 < dt <= 1.0:
                mid_theta = self.pose.theta + angular * dt / 2.0
                self.pose.x += linear * math.cos(mid_theta) * dt
                self.pose.y += linear * math.sin(mid_theta) * dt
                self.pose.theta += angular * dt
                self.pose.theta = (self.pose.theta + math.pi) % (
                    2.0 * math.pi) - math.pi
        self.pose.linear = linear
        self.pose.angular = angular
        self._last_time = now
        return self.pose
