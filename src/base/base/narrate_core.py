"""Spoken scene narration. Pure, unit-tested, no ROS.

User request: "speak out what it sees about every short distance".
Narrator accumulates travel from cmd_vel_safe (linear x dt) and,
every `speak_distance_m` metres (plus a minimum interval so TTS
is not spammed), produces one short spoken sentence describing
the current YOLO detections, the nearest LiDAR obstacle, and a
cliff/drop hazard when present.

The node publishes the sentence on `say`; speech_node speaks it.
Hazard warnings (cliff, obstacle < stop distance) are spoken
immediately instead of waiting for the distance gate.
"""
import json
from dataclasses import dataclass

MAX_ITEMS = 3


@dataclass
class NarrateParams:
    speak_distance_m: float = 1.0   # speak after this much travel
    min_interval_s: float = 4.0     # never more often than this
    max_interval_s: float = 20.0    # still speak when barely moving
    hazard_obstacle_m: float = 0.60
    min_confidence: float = 0.5
    max_items: int = 3


def _num(value, default=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if v == v else default


def parse_detections(payload, min_confidence=0.5):
    """All detections from a person_detection-style payload.

    Accepts one dict, a list, or {"detections": [...]}.
    """
    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except ValueError:
            return []
    if isinstance(payload, dict) and "detections" in payload:
        payload = payload["detections"]
    items = payload if isinstance(payload, list) else [payload]
    out = []
    for d in items:
        if not isinstance(d, dict) or "label" not in d:
            continue
        conf = _num(d.get("confidence"), 0.0)
        if conf is None or conf < min_confidence:
            continue
        out.append({"label": str(d["label"]), "confidence": conf,
                    "bearing_deg": _num(d.get("bearing_deg"), 0.0),
                    "distance_m": _num(d.get("distance_m"), None)})
    out.sort(key=lambda d: d["confidence"], reverse=True)
    return out


def _where(detection):
    dist = detection.get("distance_m")
    bearing = detection.get("bearing_deg") or 0.0
    where = ""
    if bearing >= 20.0:
        where = " to the left"
    elif bearing <= -20.0:
        where = " to the right"
    if dist is not None:
        return f" {dist:.1f} meters{where}"
    return where or " nearby"


def describe_scene(detections, nearest_m=None, cliff=False,
                   max_items=MAX_ITEMS):
    """One spoken sentence (no trailing period handling by TTS)."""
    if cliff:
        return "Warning: drop ahead, I am stopping."
    parts = []
    for det in (detections or [])[:max_items]:
        if det["label"] == "person":
            parts.append(f"person{_where(det)}")
        else:
            parts.append(f"{det['label']}{_where(det)}")
    if nearest_m is not None:
        parts.append(f"obstacle {nearest_m:.1f} meters ahead")
    if not parts:
        return "I see nothing nearby."
    return "I see " + ", ".join(parts) + "."


class Narrator:
    """Distance-gated narration state machine."""

    def __init__(self, params=None):
        self.p = params or NarrateParams()
        self.detections = []
        self.nearest_m = None
        self.cliff = False
        self._distance = 0.0       # metres since last narration
        self._last_speak = None    # monotonic time of last sentence
        self._last_linear = 0.0
        self._last_tick = None
        self._hazard_said = False

    # -- inputs -----------------------------------------------------
    def on_detection(self, payload):
        self.detections = parse_detections(
            payload, self.p.min_confidence)

    def on_nearest(self, nearest_m):
        self.nearest_m = _num(nearest_m, None)

    def on_cliff(self, cliff):
        self.cliff = bool(cliff)

    def on_vel(self, linear_x):
        self._last_linear = float(linear_x or 0.0)

    # -- timer ------------------------------------------------------
    def tick(self, now):
        """-> spoken sentence or None."""
        if self._last_tick is not None:
            dt = max(0.0, now - self._last_tick)
            self._distance += abs(self._last_linear) * dt
        self._last_tick = now
        hazard = self.cliff or (self.nearest_m is not None
                                and self.nearest_m < self.p.hazard_obstacle_m)
        if hazard and not self._hazard_said:
            self._hazard_said = True
            return self._say(
                now, describe_scene(self.detections, self.nearest_m,
                                    cliff=self.cliff,
                                    max_items=self.p.max_items))
        if not hazard:
            self._hazard_said = False
        if self._last_speak is None:
            self._last_speak = now            # first cycle: no speech
            return None
        since = now - self._last_speak
        due = (self._distance >= self.p.speak_distance_m
               and since >= self.p.min_interval_s) or \
            (since >= self.p.max_interval_s and self._distance > 0.05)
        if not due:
            return None
        return self._say(
            now, describe_scene(self.detections, self.nearest_m,
                                cliff=self.cliff,
                                max_items=self.p.max_items))

    def _say(self, now, text):
        self._last_speak = now
        self._distance = 0.0
        return text
