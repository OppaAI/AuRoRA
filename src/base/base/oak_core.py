"""OAK-D pure helpers: cliff/drop check + frame packing. No ROS/depthai.

Cliff logic: look at the lower-front band of the depth image (where
the floor in front of the robot should be).  Floor present -> band
median is a near, sane distance.  Drop/stair edge -> median jumps
far, or most pixels return nothing (0 = no return in DepthAI depth).
Either case reports cliff=True.

Thresholds are UNTUNED defaults: oak_node only publishes /oak/cliff,
nothing gates velocity on it until tuned on the real robot/floor.
"""
from __future__ import annotations

import statistics

# Band of the depth image treated as "floor in front": rows and
# columns as fractions of height/width.
BAND_ROWS = (0.65, 0.95)
BAND_COLS = (0.30, 0.70)
# Median beyond this (mm) counts as a drop, not floor.
CLIFF_FAR_MM = 1500
# Below this fraction of valid (non-zero) pixels: no-return -> drop.
MIN_VALID_FRAC = 0.25
# Depth closer than this is sensor noise / too-close, ignore pixel.
MIN_DEPTH_MM = 100


def _band_values(depth, rows=BAND_ROWS, cols=BAND_COLS):
    """Valid depth values (mm) inside the band. depth: 2-D array-like
    (nested sequences or numpy uint16). Returns (values, total)."""
    height = len(depth)
    if height == 0:
        return [], 0
    width = len(depth[0])
    if width == 0:
        return [], 0
    r0, r1 = int(rows[0] * height), max(int(rows[1] * height), int(rows[0] * height) + 1)
    c0, c1 = int(cols[0] * width), max(int(cols[1] * width), int(cols[0] * width) + 1)
    values, total = [], 0
    for row in depth[r0:r1]:
        for px in row[c0:c1]:
            total += 1
            v = int(px)
            if v >= MIN_DEPTH_MM:
                values.append(v)
    return values, total


def cliff_check(depth, far_mm=CLIFF_FAR_MM, min_valid_frac=MIN_VALID_FRAC,
                rows=BAND_ROWS, cols=BAND_COLS):
    """-> (cliff: bool, median_mm: float|None, valid_frac: float).

    Empty/stale frame (None or no pixels) -> cliff True: no floor
    evidence is treated as a suspected drop, never as safe floor.
    """
    if depth is None:
        return True, None, 0.0
    values, total = _band_values(depth, rows, cols)
    if total == 0:
        return True, None, 0.0
    valid_frac = len(values) / total
    if not values or valid_frac < min_valid_frac:
        return True, None, valid_frac
    median = float(statistics.median(values))
    return median > far_mm, median, valid_frac


def pack_image(frame, encoding):
    """Array-like frame -> (height, width, step, data bytes) for
    sensor_msgs/Image. bgr8/rgb8: HxWx3 uint8; 16UC1: HxW uint16
    little-endian (DepthAI depth is mm uint16). Raises ValueError on
    a shape that does not match the encoding."""
    height = len(frame)
    if height == 0:
        raise ValueError("empty frame")
    width = len(frame[0])
    if width == 0:
        raise ValueError("empty frame")
    if encoding in ("bgr8", "rgb8"):
        try:
            channels = len(frame[0][0])
        except TypeError:
            channels = 1
        if channels != 3:
            raise ValueError(f"{encoding} needs 3 channels")
        step = width * 3
    elif encoding == "16UC1":
        step = width * 2
    else:
        raise ValueError(f"unsupported encoding {encoding}")
    if hasattr(frame, "tobytes"):          # numpy fast path
        data = frame.tobytes()
    elif encoding == "16UC1":
        data = b"".join(int(v).to_bytes(2, "little")
                        for row in frame for v in row)
    else:
        data = bytes(int(v) for row in frame for px in row for v in px)
    if len(data) != step * height:
        raise ValueError("frame size does not match shape/encoding")
    return height, width, step, data
