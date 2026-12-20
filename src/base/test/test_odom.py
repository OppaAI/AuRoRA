"""Tests for ESP32 odometry parsing and pose integration."""
import math

from base.odom import OdomIntegrator, parse_odom


def test_parse_live_feedback_fields():
    line = (b'{"T":1001,"L":0,"R":0,"ax":32,"ay":148,'
            b'"az":8406,"odl":-71,"odr":74,"v":1230}\r\n')
    odom = parse_odom(line)
    assert odom is not None
    assert odom.left_m_s == 0.0 and odom.right_m_s == 0.0
    assert odom.raw["odl"] == -71
    assert parse_odom('{"T":1}') is None
    assert parse_odom(b"junk") is None


def test_forward_negative_speed_integrates_positive_x():
    # Waveshare convention: negative wheel speed = forward.
    integ = OdomIntegrator(wheel_base_m=0.30, odom_sign=-1)
    integ.update(-0.2, -0.2, now=0.0)
    pose = integ.update(-0.2, -0.2, now=1.0)
    assert pose.x == 0.2
    assert pose.y == 0.0
    assert pose.theta == 0.0
    assert pose.linear == 0.2
    assert pose.angular == 0.0


def test_turn_in_place_changes_heading():
    integ = OdomIntegrator(wheel_base_m=0.30, odom_sign=-1)
    integ.update(0.15, -0.15, now=0.0)
    pose = integ.update(0.15, -0.15, now=1.0)
    # signed speeds are -0.15/+0.15 -> positive yaw, no translation.
    assert pose.theta == math.pi / 2 or abs(pose.theta - 1.0) < 1e-9
    assert pose.x == 0.0 and pose.y == 0.0
    assert pose.angular == 1.0


def test_stale_feedback_does_not_jump_pose():
    integ = OdomIntegrator()
    integ.update(-0.2, -0.2, now=0.0)
    pose = integ.update(-0.2, -0.2, now=10.0)
    assert pose.x == 0.0
    assert pose.linear == 0.2
