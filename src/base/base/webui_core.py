"""WebUI pure core: drive deadman, test state, chat log, routing.

No ROS, no network, no hardware here — webui_node wires this to
topics and http.server. Drive output is cmd_vel_raw ONLY; the
safety node still vetoes. Nothing here can reach motors directly.
"""
import base64
import threading
import time

from .hwtest_core import STEPS, STEP_IDS, HwTestReport, parse_result

MAX_LINEAR = 0.4     # teleop turbo scale (config/teleop.yaml)
MAX_ANGULAR = 0.5    # teleop angular scale
HEARTBEAT_S = 0.5    # no drive heartbeat -> auto-zero

# 1x1 grey JPEG, served when no camera frame has arrived yet.
PLACEHOLDER_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    "2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFAAB"
    "AAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AvwH/2Q==")

DIRECTIONS = {  # name -> (linear sign, angular sign)
    "forward": (1, 0), "back": (-1, 0),
    "left": (0, 1), "right": (0, -1),
    "forward_left": (1, 1), "forward_right": (1, -1),
    "back_left": (-1, 1), "back_right": (-1, -1),
    "stop": (0, 0),
}
KEYS = {"w": "forward", "s": "back", "a": "left", "d": "right",
        "arrowup": "forward", "arrowdown": "back",
        "arrowleft": "left", "arrowright": "right"}


def clamp(value, limit):
    return max(-limit, min(limit, float(value)))


def drive_command(direction=None, speed=0.2, linear=None, angular=None):
    """Direction+speed or raw axes -> clamped (linear_x, angular_z)."""
    if linear is not None or angular is not None:
        return (clamp(linear or 0.0, MAX_LINEAR),
                clamp(angular or 0.0, MAX_ANGULAR))
    ls, as_ = DIRECTIONS.get(str(direction or "stop").lower(), (0, 0))
    speed = clamp(abs(float(speed or 0.0)), MAX_LINEAR)
    return (ls * speed, as_ * MAX_ANGULAR * (speed / MAX_LINEAR
                                             if speed else 0.0))


class DriveDeadman:
    """Velocity lives only while heartbeats keep arriving."""

    def __init__(self, timeout=HEARTBEAT_S, clock=time.monotonic):
        self.timeout, self.clock = timeout, clock
        self.linear = self.angular = 0.0
        self.last = None
        self._zero_sent = True

    def heartbeat(self, linear, angular):
        self.linear, self.angular = drive_command(linear=linear,
                                                  angular=angular)
        self.last = self.clock()
        self._zero_sent = (self.linear == 0.0 and self.angular == 0.0)
        return self.linear, self.angular

    def stop(self):
        self.linear = self.angular = 0.0
        self.last = None
        self._zero_sent = False   # caller must publish one zero

    def current(self):
        """(linear, angular, publish?) — publish zero once on expiry."""
        if self.last is not None and \
                self.clock() - self.last <= self.timeout:
            return self.linear, self.angular, True
        if not self._zero_sent:
            self._zero_sent = True
            self.linear = self.angular = 0.0
            return 0.0, 0.0, True
        return 0.0, 0.0, False


class ChatLog:
    def __init__(self, cap=100):
        self.cap, self.messages = cap, []
        self._lock = threading.Lock()

    def add(self, who, text):
        text = str(text or "").strip()[:500]
        if not text:
            return None
        msg = {"who": who, "text": text, "ts": time.time()}
        with self._lock:
            self.messages.append(msg)
            self.messages = self.messages[-self.cap:]
        return msg

    def list(self):
        with self._lock:
            return list(self.messages)


def chat_context(text, frame_b64=None):
    """reasoner_context payload for chat mode. No velocity, ever."""
    return {"task": "chat",
            "prompt": ("You are AuRoRA, a small home robot. Reply in "
                       "1-3 short spoken sentences, plain text only, "
                       "no JSON. Master says: " + str(text)[:500]),
            "frame": frame_b64}


class LiveLogWriter:
    """stdout stand-in forwarding each completed line to a callback
    immediately, so WebUI test prompts (e.g. mic 'say something
    now') appear while the step runs, not after it finishes."""

    def __init__(self, callback):
        self.callback = callback
        self._buf = ""

    def write(self, text):
        self._buf += str(text)
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                self.callback(line)
        return len(text)

    def flush(self):
        if self._buf.strip():
            self.callback(self._buf)
        self._buf = ""


class TestRunner:
    """One hwtest step at a time; results via HwTestReport (shared
    step list + report format with terminal hwtest)."""

    def __init__(self, date=""):
        self.report = HwTestReport(date=date)
        self.running = None        # step id or None
        self.output = {}           # id -> [lines]
        self.status = {}           # id -> idle|running|done|skipped|error|cancelled
        self.cancelled = False
        self._lock = threading.Lock()

    def steps(self):
        out = []
        for step_id, title, what, warn in STEPS:
            result, note = self.report.results.get(step_id, ("", ""))
            out.append({"id": step_id, "title": title, "what": what,
                        "warn": warn, "needs_confirm":
                        step_id == "motors_bench",
                        "status": self.status.get(step_id, "idle"),
                        "result": result, "note": note,
                        "output": "\n".join(self.output.get(step_id, []))})
        return out

    def begin(self, step_id, confirm=False):
        """-> error string or None. Bench needs explicit confirm."""
        if step_id not in STEP_IDS:
            return f"unknown step {step_id}"
        if step_id == "motors_bench" and not confirm:
            return "bench needs wheels-off-ground confirm checkbox"
        with self._lock:
            if self.running:
                return f"{self.running} already running"
            self.running, self.cancelled = step_id, False
            self.status[step_id] = "running"
            self.output[step_id] = []
        return None

    def log(self, step_id, line):
        with self._lock:
            self.output.setdefault(step_id, []).append(str(line)[:2000])
            self.output[step_id] = self.output[step_id][-200:]

    def finish(self, step_id, status, detail=""):
        with self._lock:
            if self.cancelled:
                status = "cancelled"
            self.status[step_id] = status
            if detail:
                self.output.setdefault(step_id, []).append(detail[:2000])
            if status == "skipped":
                self.report.record(step_id, "skip", detail)
            self.running = None
        return status

    def cancel(self):
        with self._lock:
            self.cancelled = bool(self.running)
            return self.running

    def record(self, step_id, result, note=""):
        parsed = parse_result(result)
        if step_id not in STEP_IDS or not parsed:
            return "bad step or result (pass/fail/skip)"
        self.report.record(step_id, parsed, note)
        return None

    def summary(self):
        return self.report.summary()

    def render_report(self):
        return self.report.render()


ROUTES = {"/": "index", "/tests": "tests", "/drive": "drive",
          "/camera.mjpg": "camera", "/api/status": "status",
          "/api/drive": "drive_cmd", "/api/stop": "stop",
          "/api/pantilt": "pantilt", "/api/look_around": "look",
          "/api/find_master": "find_master", "/api/say": "say",
          "/api/chat": "chat", "/api/tests": "tests_api",
          "/api/tests/run": "tests_run",
          "/api/tests/cancel": "tests_cancel",
          "/api/tests/result": "tests_result",
          "/api/tests/report.md": "tests_report"}


def route(path):
    return ROUTES.get(str(path or "/").split("?")[0])
