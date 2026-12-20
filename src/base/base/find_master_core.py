"""Find-master mission state machine. Pure, unit-tested, no ROS.

Sequence (user request): look around the room for master, stop in
front of him, sweep again and describe him and what he is wearing.

States: IDLE -> SEARCH -> APPROACH -> DESCRIBE -> DONE, plus
WANDER after the search rounds when wander_enabled: instead of
giving up, the robot looks around, creeps forward, turns, and
repeats (checking hazards first, and spotting a person sends it
to APPROACH). SEARCH sweeps the pan-tilt, then rotates the base
~90 deg, repeat up to max_search_rounds. APPROACH drives only
via cmd_vel_raw actions (safety gate downstream vetoes); it never
emits cmd_vel_safe or motor commands. DESCRIBE sweeps, asks the
reasoner/VLM for a spoken-style description, says the reply, or a
fallback line on timeout / no endpoint. Nothing here sleeps: the
node calls tick(now) on a timer and executes returned action dicts:
  {"type": "look_around"}
  {"type": "velocity", "linear_x": float, "angular_z": float}
  {"type": "say", "text": str}
  {"type": "reasoner_context", "context": dict}
  {"type": "state", "state": str}   (for logging)
"""
import json
import math
from dataclasses import dataclass

ARRIVED_LINE = "Here you are, master."
GIVE_UP_LINE = "I cannot find you, master."
DESCRIBE_FALLBACK = ("I found you, master, but I cannot describe "
                     "what you are wearing yet.")
DESCRIBE_PROMPT = (
    "You are a home robot looking at your master, a short man "
    "wearing glasses, the only person in this home. Describe him "
    "and what he is wearing in one or two short spoken sentences, "
    "as if speaking to him. Plain text only, no JSON, no lists.")


@dataclass
class FindMasterParams:
    stop_distance_m: float = 1.0        # stop this far in front
    approach_speed: float = 0.15        # m/s, slow indoors
    turn_speed: float = 0.5             # rad/s search rotation
    bearing_gain: float = 1.0           # angular_z per rad of bearing
    max_angular_z: float = 0.6
    face_tolerance_deg: float = 20.0    # drive fwd only when facing
    min_confidence: float = 0.5
    search_sweep_s: float = 10.0        # one pan-tilt sweep + settle
    search_rotate_s: float = 3.14       # ~90 deg at turn_speed
    max_search_rounds: int = 3
    approach_timeout_s: float = 60.0
    lost_person_s: float = 5.0          # no detection -> SEARCH again
    describe_sweep_s: float = 8.0       # sweep before asking VLM
    describe_timeout_s: float = 35.0    # reasoner HTTP timeout is 30
    wander_enabled: bool = True         # keep looking/moving, not give up
    wander_speed: float = 0.15          # creep forward between looks
    wander_look_s: float = 6.0          # pan-tilt look, stationary
    wander_drive_s: float = 3.0         # short drive, then look again
    wander_turn_s: float = 1.5          # turn ~45 deg between drives
    wander_hazard_m: float = 0.5        # don't drive forward this close


def parse_person_detection(payload, min_confidence=0.5):
    """Best person detection from a JSON payload, or None.

    Accepts one dict, a list, or {"detections": [...]}; each item
    {label, confidence, bearing_deg, distance_m} (bearing/distance
    optional). This is the contract for the future YOLO publisher;
    no publisher exists yet (OAK-D .blob/driver TODO on Jetson).
    """
    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None
    if isinstance(payload, dict) and "detections" in payload:
        payload = payload["detections"]
    items = payload if isinstance(payload, list) else [payload]
    best = None
    for d in items:
        if not isinstance(d, dict) or d.get("label") != "person":
            continue
        try:
            conf = float(d.get("confidence", 0.0))
        except (TypeError, ValueError):
            continue
        if conf < min_confidence:
            continue
        if best is None or conf > best["confidence"]:
            best = {"label": "person", "confidence": conf,
                    "bearing_deg": _num(d.get("bearing_deg"), 0.0),
                    "distance_m": _num(d.get("distance_m"), None)}
    return best


def _num(value, default):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def describe_context(frame=None, pantilt=None):
    """reasoner_context payload for the DESCRIBE step.

    frame is whatever the node last received on camera_frame
    (base64 string) or None: no camera capture is wired into ROS
    yet, so today the VLM may receive frame=None. TODO Jetson:
    publish OAK-D / pan-tilt frames to camera_frame.
    """
    return {"task": "describe", "prompt": DESCRIBE_PROMPT,
            "frame": frame, "pantilt": pantilt}


def description_from_reply(reply):
    """Spoken description from a reasoner_suggestion payload, or None."""
    if isinstance(reply, (str, bytes)):
        try:
            reply = json.loads(reply)
        except ValueError:
            return None
    if not isinstance(reply, dict):
        return None
    text = str(reply.get("description") or "").strip()
    return text[:300] if text else None


class FindMaster:
    def __init__(self, params=None):
        self.p = params or FindMasterParams()
        self.state = "IDLE"
        self.round = 0
        self.phase = None          # SEARCH: "sweep" | "rotate"
                                   # WANDER: "look" | "drive" | "turn"
        self.phase_until = 0.0
        self.cliff = False         # /oak/cliff hazard feed
        self.approach_started = 0.0
        self.last_seen = None      # (detection, monotonic time)
        self.nearest_m = None      # fallback distance source
        self.describe_stage = None  # "sweep" | "waiting"
        self.describe_until = 0.0
        self.frame = None
        self.pantilt = None

    # -- inputs -----------------------------------------------------
    def start(self, now):
        if self.state not in ("IDLE", "DONE"):
            return []
        self.round = 1
        self.last_seen = None
        return self._enter_search(now)

    def cancel(self, now):
        if self.state == "IDLE":
            return []
        self.state = "IDLE"
        return [self._state(), self._vel(0.0, 0.0)]

    def on_nearest(self, nearest_m):
        self.nearest_m = _num(nearest_m, None)

    def on_cliff(self, cliff):
        self.cliff = bool(cliff)

    def _hazard(self):
        if self.cliff:
            return True
        return self.nearest_m is not None and \
            self.nearest_m < self.p.wander_hazard_m

    def on_detection(self, detection, now):
        if detection is None or self.state not in (
                "SEARCH", "APPROACH", "WANDER"):
            return []
        self.last_seen = (detection, now)
        if self.state in ("SEARCH", "WANDER"):
            self.state = "APPROACH"
            self.approach_started = now
            return [self._state(), self._vel(0.0, 0.0)]
        return []

    def on_reasoner_reply(self, reply, now):
        if self.state != "DESCRIBE" or self.describe_stage != "waiting":
            return []
        text = description_from_reply(reply)
        self.state = "DONE"
        return [self._state(),
                {"type": "say", "text": text or DESCRIBE_FALLBACK}]

    # -- timer ------------------------------------------------------
    def tick(self, now):
        if self.state == "SEARCH":
            return self._tick_search(now)
        if self.state == "APPROACH":
            return self._tick_approach(now)
        if self.state == "DESCRIBE":
            return self._tick_describe(now)
        if self.state == "WANDER":
            return self._tick_wander(now)
        return []

    def _tick_search(self, now):
        if now < self.phase_until:
            if self.phase == "rotate":
                return [self._vel(0.0, self.p.turn_speed)]
            return []
        if self.phase == "sweep":
            self.phase = "rotate"
            self.phase_until = now + self.p.search_rotate_s
            return [self._vel(0.0, self.p.turn_speed)]
        # rotate finished: next round, wander, or give up
        if self.round >= self.p.max_search_rounds:
            if self.p.wander_enabled:
                return self._enter_wander(now)
            self.state = "DONE"
            return [self._state(), self._vel(0.0, 0.0),
                    {"type": "say", "text": GIVE_UP_LINE}]
        self.round += 1
        return self._enter_search(now)

    def _tick_approach(self, now):
        det, seen_at = self.last_seen
        if now - self.approach_started > self.p.approach_timeout_s:
            return self._back_to_search(now)
        if now - seen_at > self.p.lost_person_s:
            return self._back_to_search(now)
        distance = det["distance_m"]
        if distance is None:
            distance = self.nearest_m
        if distance is not None and distance <= self.p.stop_distance_m:
            self.state = "DESCRIBE"
            self.describe_stage = "sweep"
            self.describe_until = now + self.p.describe_sweep_s
            return [self._state(), self._vel(0.0, 0.0),
                    {"type": "say", "text": ARRIVED_LINE},
                    {"type": "look_around"}]
        bearing = math.radians(det["bearing_deg"])
        angular = max(-self.p.max_angular_z,
                      min(self.p.max_angular_z,
                          self.p.bearing_gain * bearing))
        facing = abs(det["bearing_deg"]) <= self.p.face_tolerance_deg
        linear = self.p.approach_speed if facing else 0.0
        if linear > 0.0 and self._hazard():
            # Blocked (wall/cliff ahead): turn in place instead of
            # pushing against it; approach resumes when clear.
            return [self._vel(0.0, self.p.turn_speed)]
        return [self._vel(linear, angular)]

    def _tick_wander(self, now):
        if now < self.phase_until:
            if self.phase == "drive":
                if self._hazard():
                    # Blocked: turn around in place instead of
                    # sitting still against the wall.
                    self.phase = "turn"
                    self.phase_until = now + self.p.wander_turn_s
                    return [self._vel(0.0, self.p.turn_speed)]
                return [self._vel(self.p.wander_speed, 0.0)]
            if self.phase == "turn":
                # Turning is the escape from a blockage: keep
                # rotating even while the hazard is still present.
                return [self._vel(0.0, self.p.turn_speed)]
            return []
        if self.phase == "look":
            self.phase = "drive"
            self.phase_until = now + self.p.wander_drive_s
            if self._hazard():
                self.phase = "turn"
                self.phase_until = now + self.p.wander_turn_s
                return [self._vel(0.0, self.p.turn_speed)]
            return [self._vel(self.p.wander_speed, 0.0)]
        if self.phase == "drive":
            self.phase = "turn"
            self.phase_until = now + self.p.wander_turn_s
            return [self._vel(0.0, 0.0)]
        # turn finished: look again
        self.phase = "look"
        self.phase_until = now + self.p.wander_look_s
        return [self._vel(0.0, 0.0), {"type": "look_around"}]

    def _tick_describe(self, now):
        if now < self.describe_until:
            return []
        if self.describe_stage == "sweep":
            self.describe_stage = "waiting"
            self.describe_until = now + self.p.describe_timeout_s
            return [{"type": "reasoner_context",
                     "context": describe_context(self.frame,
                                                 self.pantilt)}]
        self.state = "DONE"
        return [self._state(), {"type": "say", "text": DESCRIBE_FALLBACK}]

    # -- helpers ----------------------------------------------------
    def _enter_search(self, now):
        self.state = "SEARCH"
        self.phase = "sweep"
        self.phase_until = now + self.p.search_sweep_s
        return [self._state(), self._vel(0.0, 0.0),
                {"type": "look_around"}]

    def _enter_wander(self, now):
        self.state = "WANDER"
        self.last_seen = None
        self.phase = "look"
        self.phase_until = now + self.p.wander_look_s
        return [self._state(), self._vel(0.0, 0.0),
                {"type": "look_around"}]

    def _back_to_search(self, now):
        self.round = 1
        self.last_seen = None
        return self._enter_search(now)

    def _state(self):
        return {"type": "state", "state": self.state}

    @staticmethod
    def _vel(linear_x, angular_z):
        return {"type": "velocity", "linear_x": float(linear_x),
                "angular_z": float(angular_z)}
