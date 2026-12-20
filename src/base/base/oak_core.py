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

import math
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


COCO_LABELS = [
    "person", "bicycle", "car", "motorbike", "aeroplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep",
    "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
    "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv",
    "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
]

# DepthAI DetectionParser bbox coords are normalized 0..1 on the
# 416x416 NN input, which is a square resize of the 640x400 color
# frame. Distances use the stereo depth frame (640x400, CAM_A
# aligned), sampled in the shrunk bbox centre to avoid edges.
_SHRINK = 0.25


def _clamp01(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def bbox_depth_values(depth, xmin, ymin, xmax, ymax,
                      shrink=_SHRINK, min_mm=100, max_mm=8000):
    """Valid depth values (mm) in the shrunk bbox centre, or []."""
    if depth is None:
        return []
    height = len(depth)
    if height == 0:
        return []
    width = len(depth[0])
    if width == 0:
        return []
    x0 = (xmin + (xmax - xmin) * shrink) * width
    x1 = (xmax - (xmax - xmin) * shrink) * width
    y0 = (ymin + (ymax - ymin) * shrink) * height
    y1 = (ymax - (ymax - ymin) * shrink) * height
    if x1 <= x0 or y1 <= y0:
        x0, x1 = xmin * width, xmax * width
        y0, y1 = ymin * height, ymax * height
    r0 = max(0, int(y0))
    r1 = max(r0 + 1, min(height, int(y1)))
    c0 = max(0, int(x0))
    c1 = max(c0 + 1, min(width, int(x1)))
    values = []
    for row in depth[r0:r1]:
        for px in row[c0:c1]:
            v = int(px)
            if min_mm <= v <= max_mm:
                values.append(v)
    return values


def bbox_distance_m(depth, xmin, ymin, xmax, ymax):
    """Median bbox-centre depth -> metres, or None when no return."""
    values = bbox_depth_values(depth, xmin, ymin, xmax, ymax)
    if not values:
        return None
    return float(statistics.median(values)) / 1000.0


def bbox_bearing_deg(xmin, xmax, intrinsics=None, hfov_deg=71.0,
                     width=640):
    """Bearing of the bbox centre, degrees. Positive = left of
    straight ahead (ROS CCW), negative = right. Intrinsics may be
    DepthAI getCameraIntrinsics output: [fx,0,cx,0,fy,cy] flat or
    [[fx,0,cx],[0,fy,cy],[0,0,1]] nested, in pixels for a
    `width`-pixel-wide frame."""
    cx = (float(xmin) + float(xmax)) / 2.0
    fx = cx_px = None
    if intrinsics is not None:
        try:
            flat = []
            for part in intrinsics:
                if isinstance(part, (list, tuple)):
                    flat.extend(part)
                else:
                    flat.append(part)
            if flat[0] and len(flat) >= 3:
                fx, cx_px = float(flat[0]), float(flat[2])
        except (TypeError, ValueError, IndexError):
            fx = cx_px = None
    if fx:
        return -math.degrees(math.atan2(cx * width - cx_px, fx))
    return -(cx - 0.5) * float(hfov_deg)


def build_detections(raw, depth=None, intrinsics=None,
                     hfov_deg=71.0, min_confidence=0.5):
    """ImgDetections-like items -> JSON-ready detection dicts.

    raw items may be DepthAI ImgDetection objects (label int,
    confidence, xmin..ymax attributes) or dicts with the same keys.
    Returns [{label, confidence, bearing_deg, distance_m, xmin,
    ymin, xmax, ymax}] sorted by confidence, best first.
    """
    out = []
    for item in raw or []:
        if isinstance(item, dict):
            label_id = item.get("label")
            conf = item.get("confidence")
            xmin, ymin, xmax, ymax = (item.get("xmin"), item.get("ymin"),
                                      item.get("xmax"), item.get("ymax"))
        else:
            label_id = getattr(item, "label", None)
            conf = getattr(item, "confidence", None)
            xmin, ymin, xmax, ymax = (getattr(item, "xmin", None),
                                      getattr(item, "ymin", None),
                                      getattr(item, "xmax", None),
                                      getattr(item, "ymax", None))
        conf = _clamp01(conf)
        coords = [_clamp01(v) for v in (xmin, ymin, xmax, ymax)]
        if conf is None or conf < min_confidence or any(
                v is None or v < 0.0 or v > 1.0 for v in coords):
            continue
        if coords[2] <= coords[0] or coords[3] <= coords[1]:
            continue
        if isinstance(label_id, str):
            label = label_id
        else:
            try:
                idx = int(label_id)
            except (TypeError, ValueError):
                continue
            label = COCO_LABELS[idx] if 0 <= idx < len(COCO_LABELS) \
                else f"class{idx}"
        out.append({"label": label, "confidence": round(conf, 3),
                    "bearing_deg": round(bbox_bearing_deg(
                        coords[0], coords[2], intrinsics, hfov_deg), 1),
                    "distance_m": bbox_distance_m(depth, *coords),
                    "xmin": round(coords[0], 3),
                    "ymin": round(coords[1], 3),
                    "xmax": round(coords[2], 3),
                    "ymax": round(coords[3], 3)})
    out.sort(key=lambda d: d["confidence"], reverse=True)
    return out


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
