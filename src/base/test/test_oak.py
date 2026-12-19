"""Tests for OAK-D cliff logic + frame packing (no ROS/depthai)."""
import os

import pytest
import yaml

from base.oak_core import cliff_check, pack_image


def floor(mm=600, h=100, w=100):
    return [[mm] * w for _ in range(h)]


def test_floor_present_no_cliff():
    cliff, median, frac = cliff_check(floor())
    assert cliff is False and median == 600 and frac == 1.0


def test_drop_far_median_is_cliff():
    cliff, median, _ = cliff_check(floor(mm=4000))
    assert cliff is True and median == 4000


def test_no_return_is_cliff():
    cliff, median, frac = cliff_check(floor(mm=0))
    assert cliff is True and median is None and frac == 0.0


def test_mostly_no_return_is_cliff():
    depth = floor()
    for row in depth[65:95]:
        for i in range(30, 70):
            row[i] = 0 if i % 4 else 600   # 25% valid in band edge
    cliff, _, frac = cliff_check(depth, min_valid_frac=0.5)
    assert cliff is True and frac < 0.5


def test_empty_and_none_are_cliff():
    assert cliff_check(None)[0] is True
    assert cliff_check([])[0] is True
    assert cliff_check([[]])[0] is True


def test_band_ignores_top_of_frame():
    depth = floor(mm=5000)                 # far wall up top
    for row in depth[65:95]:               # floor in lower band
        for i in range(len(row)):
            row[i] = 700
    cliff, median, _ = cliff_check(depth)
    assert cliff is False and median == 700


def test_pack_bgr8_and_16uc1():
    h, w, step, data = pack_image([[(1, 2, 3), (4, 5, 6)]], "bgr8")
    assert (h, w, step) == (1, 2, 6) and data == bytes([1, 2, 3, 4, 5, 6])
    h, w, step, data = pack_image([[1000, 0]], "16UC1")
    assert (h, w, step) == (1, 2, 4)
    assert data == (1000).to_bytes(2, "little") + b"\x00\x00"
    with pytest.raises(ValueError):
        pack_image([[1, 2]], "bgr8")
    with pytest.raises(ValueError):
        pack_image([], "16UC1")


def test_node_imports_without_depthai_or_ros():
    # depthai is imported lazily inside _start; rclpy absence is
    # guarded, so importing the module must never crash tests.
    import base.oak_node as oak_node
    assert callable(oak_node.main)


def test_oak_yaml_is_ros_params():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "config", "oak.yaml")) as f:
        cfg = yaml.safe_load(f)
    params = cfg["oak_node"]["ros__parameters"]
    assert params["fps"] == 15.0
    assert params["cliff_far_mm"] == 1500
