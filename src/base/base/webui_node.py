"""AuRoRA WebUI: face page + tests page + drive/chat/camera page.

/face is the robot face in the browser (same PIL renderer, state
topics and volume lips as the LCD display_node, MJPEG /face.mjpg),
so the face survives a dead/absent LCD panel. display_node itself
is untouched and still drives the panel when it works.

Stdlib http.server only, no Gradio/CDN. LAN ONLY, no auth in v1 —
never port-forward. Drive publishes cmd_vel_raw ONLY (safety gate
vetoes), deadman heartbeat: >0.5 s silence -> zero velocity.
Pan-tilt via pantilt_cmd/look_around, speech via say, mission via
find_master. Camera MJPEG from Image/CompressedImage topics
(params oak_image_topic / pantilt_image_topic), JPEG via PIL when
available, placeholder frame otherwise. Latest frame is also
published base64 on camera_frame (1 Hz) so find-master describe
gets a real frame.
"""
import base64
import builtins
import contextlib
import datetime
import io
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .webui_core import (PLACEHOLDER_JPEG, ChatLog, DriveDeadman,
                         FaceTracker, LiveLogWriter, TestRunner,
                         chat_context, drive_command, route)
from .webui_pages import PAGES

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import Twist, Vector3
    from sensor_msgs.msg import CompressedImage, Image
    from std_msgs.msg import Bool, Float32, String
except ImportError:
    rclpy = None


def encode_jpeg(msg):
    """sensor_msgs/Image -> JPEG bytes via PIL, else None."""
    try:
        from PIL import Image as PILImage
    except ImportError:
        return None
    enc = (msg.encoding or "").lower()
    modes = {"rgb8": ("RGB", None), "bgr8": ("RGB", (2, 1, 0)),
             "mono8": ("L", None), "rgba8": ("RGBA", None),
             "bgra8": ("RGBA", (2, 1, 0, 3))}
    if enc not in modes:
        return None
    mode, bands = modes[enc]
    try:
        img = PILImage.frombytes(mode, (msg.width, msg.height),
                                 bytes(msg.data))
        if bands:
            parts = img.split()
            img = PILImage.merge(mode, [parts[i] for i in bands])
        if img.mode == "RGBA":
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return buf.getvalue()
    except Exception:
        return None


class WebUi:
    """State + actions; publish callbacks injected (ROS or tests)."""

    def __init__(self, publish=None, date=None):
        self.publish = publish or (lambda topic, value: None)
        self.deadman = DriveDeadman()
        self.chat = ChatLog()
        self.tests = TestRunner(
            date=date or datetime.date.today().isoformat())
        self.status = {"nearest_obstacle_m": None, "sensors_fresh": False,
                       "pantilt": {"pan": 0.0, "tilt": 0.0},
                       "find_master_state": "unknown", "speaking": False,
                       "autonomous": False, "detections": []}
        self.frames = {"oak": None, "pantilt": None}   # jpeg bytes
        self._frame_pub_at = 0.0
        self.face = FaceTracker()

    # --- inbound ROS state ---
    def on_status(self, key, value):
        self.status[key] = value
        if key == "find_master_state":
            self.status["autonomous"] = str(value or "unknown") not in (
                "IDLE", "DONE", "unknown")
        self.face.on_status(key, value)

    def on_rms(self, level):
        self.face.on_rms(level)

    def on_person(self, text):
        self.face.on_person(text)
        try:
            payload = json.loads(text) if isinstance(
                text, (str, bytes)) else text
        except ValueError:
            return
        items = payload.get("detections") if isinstance(
            payload, dict) else payload
        if isinstance(items, dict):
            items = [items]
        if isinstance(items, list):
            self.status["detections"] = [
                {"label": str(d.get("label", "?")),
                 "confidence": round(float(d.get("confidence", 0)), 2),
                 "distance_m": d.get("distance_m"),
                 "bearing_deg": d.get("bearing_deg")}
                for d in items[:5] if isinstance(d, dict)]

    def on_cmd_vel(self, linear, angular):
        self.face.on_cmd_vel(linear, angular)

    def on_thinking(self):
        self.face.on_thinking()

    def face_jpeg(self):
        return self.face.render_jpeg() or PLACEHOLDER_JPEG

    def on_frame(self, source, jpeg):
        if jpeg:
            self.frames[source] = jpeg
            now = time.monotonic()
            if now - self._frame_pub_at >= 1.0:   # feed describe VLM
                self._frame_pub_at = now
                self.publish("camera_frame",
                             base64.b64encode(jpeg).decode())

    def on_heard(self, text):
        self.chat.add("heard", text)
        self.face.on_heard(text)

    def on_suggestion(self, data):
        try:
            sug = json.loads(data) if isinstance(data, str) else data
        except ValueError:
            return
        text = ""
        if sug.get("action") == "chat":
            text = sug.get("reply") or ""
            if not text and sug.get("reason"):
                self.face.on_reply("")
                self.chat.add("robot", f"({sug['reason']})")
                return
        elif sug.get("action") == "describe":
            text = sug.get("description") or ""
        self.face.on_reply(text)
        if text:
            self.chat.add("robot", text)
            self.publish("say", text)

    # --- actions ---
    def drive(self, body):
        linear, angular = drive_command(
            direction=body.get("direction"), speed=body.get("speed", 0.2),
            linear=body.get("linear"), angular=body.get("angular"))
        self.deadman.heartbeat(linear, angular)
        self.publish("cmd_vel_raw", (linear, angular))
        return {"linear": linear, "angular": angular}

    def stop(self):
        self.deadman.stop()
        self.publish("cmd_vel_raw", (0.0, 0.0))
        return {"stopped": True}

    def autonomous(self, body):
        """Start/stop autonomous action (find_master mission).

        Publishes find_master Bool, which find_master_node turns
        into SEARCH/WANDER/APPROACH/DESCRIBE; velocity still goes
        through cmd_vel_raw + safety_node. Stop sends find_master
        false (machine cancels, zeroes velocity) plus a zero.
        """
        on = bool(body.get("on"))
        self.publish("find_master", on)
        self.status["autonomous"] = on
        if not on:
            self.stop()
        return {"autonomous": on}

    def tick(self):
        """10 Hz: publish zero once when heartbeat expires."""
        linear, angular, publish = self.deadman.current()
        if publish and linear == 0.0 and angular == 0.0:
            self.publish("cmd_vel_raw", (0.0, 0.0))

    def pantilt(self, body):
        pan = max(-90.0, min(90.0, float(body.get("pan", 0))))
        tilt = max(-90.0, min(90.0, float(body.get("tilt", 0))))
        self.publish("pantilt_cmd", (pan, tilt))
        return {"pan": pan, "tilt": tilt}

    def chat_send(self, body):
        text = str(body.get("text") or "").strip()
        if not text:
            return {"error": "empty text"}
        self.chat.add("me", text)
        frame = self.frames["oak"] or self.frames["pantilt"]
        self.publish("reasoner_context", json.dumps(chat_context(
            text, base64.b64encode(frame).decode() if frame else None)))
        return {"sent": True}

    def status_json(self):
        out = dict(self.status)
        out["face_state"] = self.face.state_label()
        out["camera"] = {k: bool(v) for k, v in self.frames.items()}
        out["chat"] = self.chat.list()
        return out

    # --- tests ---
    def run_test(self, body):
        step_id = body.get("id")
        err = self.tests.begin(step_id, confirm=bool(body.get("confirm")))
        if err:
            return {"error": err}
        threading.Thread(target=self._test_thread, args=(step_id,),
                         daemon=True).start()
        return {"running": step_id}

    def _test_thread(self, step_id):
        from . import hwtest
        # Stream lines live: prompts like mic "say something now"
        # must reach the page while the step runs, not after.
        writer = LiveLogWriter(
            lambda line: self.tests.log(step_id, line))
        old_input = builtins.input
        builtins.input = lambda prompt="": "YES"   # UI confirm already
        try:
            with contextlib.redirect_stdout(writer):
                detail = hwtest.ACTIONS[step_id]()
            status = "done"
        except hwtest.SkipStep as exc:
            detail, status = str(exc), "skipped"
        except Exception as exc:                    # never kill server
            detail, status = f"{type(exc).__name__}: {exc}", "error"
        finally:
            builtins.input = old_input
            writer.flush()
        self.tests.finish(step_id, status, detail)
        if self.tests.cancelled:
            self.stop()

    def cancel_test(self):
        running = self.tests.cancel()
        self.stop()
        self.publish("find_master", False)
        return {"cancelled": running}


def make_handler(ui):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else \
                (body if isinstance(body, str) else
                 json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urlparse(self.path)
            name = route(parsed.path)
            if name in PAGES:
                self._send(200, PAGES[name], "text/html; charset=utf-8")
            elif name == "status":
                self._send(200, ui.status_json())
            elif name == "tests_api":
                self._send(200, {"steps": ui.tests.steps(),
                                 "summary": ui.tests.summary(),
                                 "running": ui.tests.running})
            elif name == "tests_report":
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown")
                self.send_header(
                    "Content-Disposition",
                    f"attachment; filename=hwtest-report-"
                    f"{ui.tests.report.date}.md")
                body = ui.tests.render_report().encode()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif name == "camera":
                self._mjpeg(parse_qs(parsed.query).get(
                    "src", ["oak"])[0])
            elif name == "face_mjpg":
                self._mjpeg("face")
            elif name == "face_jpg":
                # Single frame; /face page polls this with a
                # cache-busting query. Some browsers show only the
                # first MJPEG frame in an <img> (static face), so
                # polling is the reliable path; MJPEG stays for
                # clients that stream it fine.
                jpeg = ui.face_jpeg()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpeg)))
                self.send_header("Cache-Control",
                                 "no-store, no-cache, must-revalidate")
                self.end_headers()
                self.wfile.write(jpeg)
            else:
                self._send(404, {"error": "not found"})

        def _mjpeg(self, source):
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control",
                             "no-store, no-cache, must-revalidate")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            try:
                while True:
                    jpeg = ui.face_jpeg() if source == "face" else \
                        ui.frames.get(source) or PLACEHOLDER_JPEG
                    self.wfile.write(
                        b"--frame\r\nContent-Type: image/jpeg\r\n"
                        b"Content-Length: " +
                        str(len(jpeg)).encode() + b"\r\n\r\n" +
                        jpeg + b"\r\n")
                    self.wfile.flush()
                    time.sleep(0.2)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            name = route(self.path)
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, TypeError):
                body = {}
            actions = {
                "drive_cmd": lambda: ui.drive(body),
                "stop": ui.stop,
                "pantilt": lambda: ui.pantilt(body),
                "look": lambda: (ui.publish("look_around", True),
                                 {"look_around": True})[1],
                "find_master": lambda: (
                    ui.publish("find_master", bool(body.get("on"))),
                    {"find_master": bool(body.get("on"))})[1],
                "autonomous": lambda: ui.autonomous(body),
                "say": lambda: (ui.publish(
                    "say", str(body.get("text") or "")[:300]),
                    {"said": True})[1],
                "chat": lambda: ui.chat_send(body),
                "tests_run": lambda: ui.run_test(body),
                "tests_cancel": ui.cancel_test,
                "tests_result": lambda: (
                    {"error": err} if (err := ui.tests.record(
                        body.get("id"), body.get("result"),
                        body.get("note", ""))) else {"recorded": True}),
            }
            if name in actions:
                self._send(200, actions[name]())
            else:
                self._send(404, {"error": "not found"})

    return Handler


def serve(ui, port):
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(ui))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if rclpy:
    class WebUiNode(Node):
        def __init__(self):
            super().__init__("webui_node")
            self.declare_parameter(
                "port", int(os.environ.get("WEBUI_PORT", "8088")))
            self.declare_parameter(
                "oak_image_topic", "/oak/color/image_raw")
            self.declare_parameter("pantilt_image_topic",
                                   "/pantilt/image")
            self.pubs = {
                "cmd_vel_raw": self.create_publisher(
                    Twist, "cmd_vel_raw", 10),
                "pantilt_cmd": self.create_publisher(
                    Vector3, "pantilt_cmd", 10),
                "look_around": self.create_publisher(
                    Bool, "look_around", 10),
                "find_master": self.create_publisher(
                    Bool, "find_master", 10),
                "say": self.create_publisher(String, "say", 10),
                "reasoner_context": self.create_publisher(
                    String, "reasoner_context", 10),
                "camera_frame": self.create_publisher(
                    String, "camera_frame", 10),
            }
            self.ui = WebUi(publish=self._publish)
            self.create_subscription(
                Float32, "nearest_obstacle_m",
                lambda m: self.ui.on_status("nearest_obstacle_m",
                                            round(m.data, 2)), 10)
            self.create_subscription(
                Bool, "sensors_fresh",
                lambda m: self.ui.on_status("sensors_fresh", m.data), 10)
            self.create_subscription(
                Vector3, "pantilt_state",
                lambda m: self.ui.on_status(
                    "pantilt", {"pan": m.x, "tilt": m.y}), 10)
            self.create_subscription(
                String, "find_master_state",
                lambda m: self.ui.on_status("find_master_state",
                                            m.data), 10)
            self.create_subscription(
                Bool, "speaking",
                lambda m: self.ui.on_status("speaking", m.data), 10)
            self.create_subscription(
                String, "heard_text",
                lambda m: self.ui.on_heard(m.data), 10)
            self.create_subscription(
                String, "reasoner_suggestion",
                lambda m: self.ui.on_suggestion(m.data), 10)
            # Face-only state, same topics display_node uses.
            self.create_subscription(
                Float32, "audio_rms",
                lambda m: self.ui.on_rms(m.data), 10)
            self.create_subscription(
                String, "person_detection",
                lambda m: self.ui.on_person(m.data), 10)
            self.create_subscription(
                Twist, "cmd_vel_safe",
                lambda m: self.ui.on_cmd_vel(m.linear.x,
                                             m.angular.z), 10)
            self.create_subscription(
                String, "reasoner_context",
                lambda m: self.ui.on_thinking(), 10)
            self.create_subscription(
                String, "heard",
                lambda m: self.ui.face.on_heard(m.data), 10)
            for source, param in (("oak", "oak_image_topic"),
                                  ("pantilt", "pantilt_image_topic")):
                topic = self.get_parameter(param).value
                self.create_subscription(
                    Image, topic,
                    lambda m, s=source: self.ui.on_frame(
                        s, encode_jpeg(m)), 5)
                self.create_subscription(
                    CompressedImage, topic + "/compressed",
                    lambda m, s=source: self.ui.on_frame(
                        s, bytes(m.data)), 5)
            self.create_timer(0.1, self.ui.tick)
            port = int(self.get_parameter("port").value)
            serve(self.ui, port)
            self.get_logger().warn(
                f"WebUI http://0.0.0.0:{port} LAN ONLY, no auth — "
                "never port-forward")

        def _publish(self, topic, value):
            pub = self.pubs[topic]
            if topic == "cmd_vel_raw":
                msg = Twist()
                msg.linear.x, msg.angular.z = value
            elif topic == "pantilt_cmd":
                msg = Vector3(x=value[0], y=value[1], z=0.0)
            elif topic in ("look_around", "find_master"):
                msg = Bool(data=bool(value))
            else:
                msg = String(data=str(value))
            pub.publish(msg)


def main():
    if rclpy is None:
        raise SystemExit("rclpy required (ROS 2 Jazzy)")
    rclpy.init()
    node = WebUiNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.ui.stop()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
