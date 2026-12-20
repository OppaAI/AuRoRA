"""display_node: show the robot status on the Waveshare 1.5in SPI LCD.

Subscribes to the existing status topics and paints a 240x280 panel:
state badge (idle / thinking / speaking / moving / alert / error),
obstacle distance, sensor freshness, pan-tilt, mission state, person
detection, camera presence, last heard text and last reply.

The panel is optional: if the SPI device or control lines are missing
the node logs a warning, keeps tracking state, and retries the hardware
every 30 s, so the robot still runs without the screen.
"""
from __future__ import annotations

import json
import time

from geometry_msgs.msg import Twist, Vector3
from rclpy.node import Node
from std_msgs.msg import Bool, Float32, String

from PIL import Image

from .display_core import (FACE_Y_OFFSET, RobotStatus,
                           format_display_status, reinit_due,
                           render_face, render_splash, render_status)


class DisplayNode(Node):
    """Feeds the SPI panel from the robot's status topics."""

    def __init__(self):
        super().__init__("display_node")
        self.declare_parameter("enabled", True)
        self.declare_parameter("spi_bus", 0)
        self.declare_parameter("spi_device", 0)
        self.declare_parameter("spi_freq", 5_000_000)
        self.declare_parameter("dc_pin", 25)
        self.declare_parameter("rst_pin", 27)
        self.declare_parameter("bl_pin", 12)
        self.declare_parameter("refresh_hz", 5.0)
        self.declare_parameter("retry_s", 30.0)
        self.declare_parameter("reinit_s", 30.0)
        self.declare_parameter("splash_s", 2.0)
        self.declare_parameter("rotate_deg", 90)
        self.declare_parameter("display_mode", "face")
        self.declare_parameter("face_y_offset", FACE_Y_OFFSET)

        self.enabled = bool(self.get_parameter("enabled").value)
        self.refresh_hz = max(0.5, float(self.get_parameter("refresh_hz").value))
        self.retry_s = float(self.get_parameter("retry_s").value)
        self.reinit_s = float(self.get_parameter("reinit_s").value)
        self.splash_s = float(self.get_parameter("splash_s").value)

        self.status = RobotStatus()
        self._rms = 0.0
        self._rms_at = 0.0
        self._mouth = 0.0
        self._lcd = None
        self._lcd_error = ""
        self._retry_at = 0.0
        self._started_at = time.monotonic()
        self._last_camera = 0.0
        self._last_draw = 0.0
        self._last_tick = 0.0
        self._last_image = None
        self._frames = 0
        self._connect_attempts = 0
        self._reinits = 0
        self._last_reinit = time.monotonic()
        self._status_pub = self.create_publisher(String, "display/status", 10)

        self.create_subscription(Float32, "nearest_obstacle_m",
                                 self._on_obstacle, 10)
        self.create_subscription(Bool, "sensors_fresh", self._on_sensors, 10)
        self.create_subscription(Vector3, "pantilt_state", self._on_pantilt, 10)
        self.create_subscription(String, "find_master_state",
                                 self._on_mission, 10)
        self.create_subscription(Bool, "speaking", self._on_speaking, 10)
        self.create_subscription(Float32, "audio_rms", self._on_rms, 10)
        self.create_subscription(String, "heard", self._on_heard, 10)
        self.create_subscription(String, "reasoner_context",
                                 self._on_reasoner_context, 10)
        self.create_subscription(String, "reasoner_suggestion",
                                 self._on_reasoner_suggestion, 10)
        self.create_subscription(String, "person_detection",
                                 self._on_person, 10)
        self.create_subscription(Twist, "cmd_vel_safe", self._on_cmd_vel, 10)
        self.create_subscription(String, "camera_frame", self._on_camera, 10)

        self.create_timer(1.0 / self.refresh_hz, self._tick)
        self.create_timer(1.0, self._publish_status)

        if self.enabled:
            self._connect_lcd()
        else:
            self.get_logger().info("display_node disabled by parameter")

    # --- topic callbacks ---
    def _on_obstacle(self, msg):
        self.status.obstacle_m = float(msg.data)

    def _on_sensors(self, msg):
        self.status.sensors_fresh = bool(msg.data)
        # Stale scan republishes last nearest; untrust it for ALERT.
        self.status.obstacle_stale = not bool(msg.data)

    def _on_pantilt(self, msg):
        self.status.pan_deg = float(msg.x)
        self.status.tilt_deg = float(msg.y)

    def _on_mission(self, msg):
        self.status.mission_state = msg.data.strip() or "unknown"

    def _on_rms(self, msg):
        self._rms = float(msg.data)
        self._rms_at = time.monotonic()

    def _on_speaking(self, msg):
        self.status.speaking = bool(msg.data)

    def _on_heard(self, msg):
        text = msg.data.strip()
        if text:
            self.status.heard = text

    def _on_reasoner_context(self, _msg):
        self.status.thinking = True

    def _on_reasoner_suggestion(self, msg):
        self.status.thinking = False
        reply = ""
        try:
            data = json.loads(msg.data)
        except (TypeError, ValueError):
            data = {}
        if isinstance(data, dict):
            reply = (data.get("reply") or data.get("description")
                     or data.get("text") or "")
        reply = str(reply).replace("```json", "").replace("```", "").strip()
        if reply:
            self.status.reply = reply

    def _on_person(self, msg):
        self.status.person = msg.data.strip()

    def _on_cmd_vel(self, msg):
        self.status.moving = (abs(msg.linear.x) > 0.01
                              or abs(msg.angular.z) > 0.01)

    def _on_camera(self, _msg):
        self._last_camera = time.monotonic()

    def _publish_status(self) -> None:
        msg = String()
        msg.data = format_display_status(
            ready=self._lcd is not None, frames=self._frames,
            state=self.status.state()[0], error=self._lcd_error,
            retry_in_s=self._retry_at - time.monotonic())
        if self._lcd is not None:
            msg.data += (f" reinits={self._reinits} "
                         f"spi={int(self.get_parameter('spi_freq').value)}Hz")
        self._status_pub.publish(msg)

    # --- hardware ---
    def _connect_lcd(self) -> bool:
        """Bring the panel up; False when the hardware is not usable."""
        self._connect_attempts += 1
        try:
            from .waveshare_lcd import WaveshareLCD15
            spi_bus = int(self.get_parameter("spi_bus").value)
            spi_device = int(self.get_parameter("spi_device").value)
            try:
                import spidev
                spi = spidev.SpiDev(spi_bus, spi_device)
            except ImportError:      # fallback if python3-spidev missing
                from .display_spi import SpiDev
                spi = SpiDev(spi_bus, spi_device)
            lcd = WaveshareLCD15(
                spi=spi,
                spi_freq=int(self.get_parameter("spi_freq").value),
                rst=int(self.get_parameter("rst_pin").value),
                dc=int(self.get_parameter("dc_pin").value),
                bl=int(self.get_parameter("bl_pin").value))
            lcd.Init()
            lcd.clear()
            self._lcd = lcd
            self._last_reinit = time.monotonic()
            self._lcd_error = ""
            self.get_logger().info(
                f"LCD ready: {lcd.width}x{lcd.height} on "
                f"spidev{spi_bus}.{spi_device} "
                f"spi_freq={int(self.get_parameter('spi_freq').value)}Hz "
                f"(DC={self.get_parameter('dc_pin').value}, "
                f"RST={self.get_parameter('rst_pin').value}, "
                f"BL={self.get_parameter('bl_pin').value})")
            return True
        except Exception as exc:                      # never kill the robot
            self._lcd = None
            self._lcd_error = f"{type(exc).__name__}: {exc}"
            self.get_logger().warn(
                f"LCD unavailable (attempt {self._connect_attempts}, "
                f"retry every {self.retry_s:.0f}s, panel will stay "
                f"black): {self._lcd_error}")
            return False

    def _mode(self) -> str:
        return str(self.get_parameter("display_mode").value)

    def _push(self, image) -> None:
        if self._lcd is None:
            return
        try:
            self._lcd.ShowImage(image)
            self._frames += 1
            if self._frames == 1:
                self.get_logger().info(
                    "LCD first frame pushed (face should be visible; "
                    "black panel now = backlight/wiring, check "
                    "/display/status)")
        except Exception as exc:
            self.get_logger().warn(
                f"LCD write failed after {self._frames} frames: "
                f"{type(exc).__name__}: {exc}")
            try:
                self._lcd.module_exit()
            except Exception:
                pass
            self._lcd = None
            self._lcd_error = f"{type(exc).__name__}: {exc}"
            self._retry_at = time.monotonic() + self.retry_s

    # --- main loop ---
    def _tick(self) -> None:
        now = time.monotonic()
        if self._lcd is None and self.enabled and now >= self._retry_at:
            self._retry_at = now + self.retry_s
            if self._connect_lcd():
                self._last_draw = 0.0
        self._last_tick = 0.0

        if not self.enabled or self._lcd is None:
            return
        # Self-heal: a glitched SPI command can sleep/blank the
        # ST7789 while ShowImage keeps succeeding (deformed face,
        # then black, status still ready).  Full Init() every
        # reinit_s (0 disables) recovers without a restart.
        if reinit_due(now, self._last_reinit, self.reinit_s):
            self._last_reinit = now
            try:
                self._lcd.Init()
                self._reinits += 1
                self.get_logger().info(
                    f"LCD periodic re-init #{self._reinits} "
                    f"(every {self.reinit_s:.0f}s, "
                    f"spi_freq={int(self.get_parameter('spi_freq').value)}Hz)")
            except Exception as exc:
                self.get_logger().warn(
                    f"LCD re-init failed after {self._frames} frames: "
                    f"{type(exc).__name__}: {exc}")
                try:
                    self._lcd.module_exit()
                except Exception:
                    pass
                self._lcd = None
                self._lcd_error = f"{type(exc).__name__}: {exc}"
                self._retry_at = now + self.retry_s
                return
        if now - self._last_draw < 1.0 / self.refresh_hz:
            return
        self._last_draw = now

        self.status.uptime_s = now - self._started_at
        # Volume lips: speech_node publishes audio RMS (~20 Hz) on
        # `audio_rms`; smooth attack/release, decay when stale.
        # Speaking with no recent level -> None = fake-flap fallback
        # in render_face, so speech is visible either way.
        dt = min(0.5, max(0.01, now - self._last_tick)) \
            if self._last_tick else 0.1
        self._last_tick = now
        fresh = now - self._rms_at < 0.4
        target = self._rms if fresh else 0.0
        rate = 20.0 if target > self._mouth else 8.0
        self._mouth += (target - self._mouth) * min(1.0, rate * dt)
        if self.status.speaking and fresh:
            mouth_open = self._mouth
        elif self.status.speaking:
            mouth_open = None
        else:
            mouth_open = None
        self.status.clock = time.strftime("%H:%M:%S")
        self.status.camera_seen = (now - self._last_camera) < 5.0

        # Panel is mounted sideways: render landscape, transpose into the
        # native 240x280 framebuffer so text reads upright on the mount.
        rotate_deg = int(self.get_parameter("rotate_deg").value) % 360
        mode = self._mode()
        face = mode == "face"
        if rotate_deg in (90, 270):
            if now - self._started_at < self.splash_s:
                image = render_splash(width=280, height=240)
            elif face:
                image = render_face(
                    self.status, width=280, height=240,
                    now=self.status.uptime_s, mouth_open=mouth_open,
                    y_offset=int(self.get_parameter("face_y_offset").value))
            else:
                image = render_status(self.status, width=280, height=240)
            image = image.transpose(
                Image.ROTATE_90 if rotate_deg == 90 else Image.ROTATE_270)
        elif now - self._started_at < self.splash_s:
            image = render_splash()
        elif face:
            image = render_face(
                self.status, now=self.status.uptime_s,
                mouth_open=mouth_open,
                y_offset=int(self.get_parameter("face_y_offset").value))
        else:
            image = render_status(self.status)
        self._push(image)

    def destroy_node(self):
        if self._lcd is not None:
            try:
                self._lcd.module_exit()
            except Exception:
                pass
            self._lcd = None
        return super().destroy_node()


def main(args=None):
    import rclpy
    rclpy.init(args=args)
    node = DisplayNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
