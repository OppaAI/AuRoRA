"""Tests for OAK-D cliff logic + frame packing (no ROS/depthai)."""
import os

import pytest
import yaml

from base.oak_core import (build_detections, cliff_check, pack_image,
                           bbox_bearing_deg, bbox_distance_m)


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


def _depth(h=100, w=100, mm=2000):
    return [[mm] * w for _ in range(h)]


def test_bbox_distance_uses_median_centre():
    depth = _depth(mm=0)
    for r in range(40, 60):
        for c in range(40, 60):
            depth[r][c] = 1500
    assert bbox_distance_m(depth, 0.4, 0.4, 0.6, 0.6) == 1.5
    assert bbox_distance_m(_depth(mm=0), 0.4, 0.4, 0.6, 0.6) is None
    assert bbox_distance_m(None, 0.4, 0.4, 0.6, 0.6) is None


def test_bbox_bearing_intrinsics_and_fallback():
    # Centre frame with fx=400, cx=320 on a 640-wide frame: zero.
    assert bbox_bearing_deg(0.45, 0.55, [400, 0, 320]) == 0.0
    # Object right of centre (u=512) -> negative (right) bearing.
    b = bbox_bearing_deg(0.75, 0.85, [400, 0, 320])
    assert b < 0 and abs(b - (-25.6)) < 1.0
    # Fallback HFOV: right of centre -> negative.
    assert bbox_bearing_deg(0.6, 0.8, None) < 0


def test_build_detections_labels_distances_filters():
    depth = _depth(mm=2000)
    dets = build_detections([
        {"label": 0, "confidence": 0.9, "xmin": 0.4, "ymin": 0.4,
         "xmax": 0.6, "ymax": 0.6},
        {"label": 2, "confidence": 0.4, "xmin": 0.1, "ymin": 0.1,
         "xmax": 0.3, "ymax": 0.3},
        {"label": 15, "confidence": 0.8, "xmin": 0.0, "ymin": 0.0,
         "xmax": 0.2, "ymax": 0.4},
    ], depth, [400, 0, 320], 71.0, 0.5)
    assert [d["label"] for d in dets] == ["person", "cat"]
    assert dets[0]["distance_m"] == 2.0
    assert dets[0]["bearing_deg"] == 0.0
    assert dets[0]["confidence"] == 0.9


def test_find_yolo_blob_searches_known_paths(tmp_path):
    import base.oak_node as oak_node
    blob = tmp_path / "yolov8n.blob"
    blob.write_bytes(b"x")
    assert oak_node.find_yolo_blob(str(blob)) == str(blob)
    assert oak_node.find_yolo_blob("/nonexistent/x.blob") is None or \
        oak_node.find_yolo_blob("/nonexistent/x.blob") == \
        oak_node.find_yolo_blob("")
