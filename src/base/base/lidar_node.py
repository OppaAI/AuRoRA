"""lidar_node: LDROBOT D500 (STL-19P/LD19 protocol) -> /scan.

Own driver (lidar_core parser), no third-party ROS package: the
old ldlidar_node submodule was removed and never actually landed
as a gitlink, so base.launch.py died on a missing package.

Publishes:
  /scan          sensor_msgs/LaserScan, frame lidar_link,
                 angle 0 = front, CCW positive (lidar clockwise
                 angles negated in lidar_core)
  /lidar/status  std_msgs/String, "running port=... baud=...
                 speed=...deg/s" / "not-ready: <reason>"

pyserial is imported lazily: missing package, missing port, or
permission denied logs a warning, publishes not-ready, and
retries every retry_s instead of crashing the launch.  No
packets for stale_s closes and reopens the port.
"""
from __future__ import annotations

import glob
import math
import time

try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import String
except ImportError:                       # unit tests without ROS
    rclpy = None

from .lidar_core import (DEFAULT_BAUD, RANGE_MAX_M, RANGE_MIN_M,
                         PacketParser, ScanAssembler, pick_port)

if rclpy:
    class LidarNode(Node):
        def __init__(self):
            super().__init__("lidar_node")
            self.declare_parameter("port", "auto")
            self.declare_parameter("baud", DEFAULT_BAUD)
            self.declare_parameter("frame_id", "lidar_link")
            self.declare_parameter("scan_topic", "/scan")
            self.declare_parameter("bins", 720)
            self.declare_parameter("range_min_m", RANGE_MIN_M)
            self.declare_parameter("range_max_m", RANGE_MAX_M)
            self.declare_parameter("angle_offset_deg", 0.0)
            self.declare_parameter("retry_s", 8.0)
            self.declare_parameter("stale_s", 3.0)

            p = lambda name: self.get_parameter(name).value
            self.port_cfg = str(p("port"))
            self.baud = int(p("baud"))
            self.frame_id = str(p("frame_id"))
            self.retry_s = max(1.0, float(p("retry_s")))
            self.stale_s = max(0.5, float(p("stale_s")))
            self.assembler = ScanAssembler(
                bins=int(p("bins")),
                range_min_m=float(p("range_min_m")),
                range_max_m=float(p("range_max_m")),
                angle_offset_deg=float(p("angle_offset_deg")))
            self.parser = PacketParser()

            self.pub_scan = self.create_publisher(
                LaserScan, str(p("scan_topic")), 5)
            self.pub_status = self.create_publisher(
                String, "/lidar/status", 5)

            self.ser = None
            self.port = ""
            self._next_retry = 0.0
            self._last_packet = 0.0
            self._status = ""
            self._scans = 0
            self._speed_deg_s = 0

            self._set_status("not-ready: starting")
            self.create_timer(0.01, self._tick)
            self.create_timer(1.0, self._status_tick)
            self._start()

        # --- status ---
        def _set_status(self, text):
            if text != self._status:
                self._status = text
                self.pub_status.publish(String(data=text))

        def _status_tick(self):
            if self.ser is not None:
                self._set_status(
                    f"running port={self.port} baud={self.baud} "
                    f"speed={self._speed_deg_s}deg/s")
            self.pub_status.publish(String(data=self._status))

        # --- serial lifecycle ---
        def _start(self) -> bool:
            try:
                import serial
            except ImportError as exc:
                return self._fail(f"pyserial not installed: {exc}")
            self.port = pick_port(
                glob.glob("/dev/serial/by-id/*")
                + glob.glob("/dev/ttyACM*")
                + glob.glob("/dev/ttyUSB*"), self.port_cfg)
            try:
                self.ser = serial.Serial(self.port, self.baud,
                                         timeout=0)
            except Exception as exc:      # missing/permission/busy
                hint = (" (dialout group? ls -l /dev/ttyACM* /dev/ttyUSB* "
                        "/dev/serial/by-id/)"
                        if "permission" in str(exc).lower() else "")
                return self._fail(
                    f"{self.port}: {type(exc).__name__}: {exc}{hint}")
            self.parser = PacketParser()
            self._last_packet = time.monotonic()
            self._set_status(
                f"running port={self.port} baud={self.baud} "
                f"speed=0deg/s")
            self.get_logger().info(
                f"D500 lidar open {self.port} @ {self.baud}")
            return True

        def _fail(self, reason) -> bool:
            self._next_retry = time.monotonic() + self.retry_s
            self._set_status(f"not-ready: {reason}")
            self.get_logger().warn(
                f"lidar unavailable ({reason}); "
                f"retry in {self.retry_s:g}s")
            return False

        def _stop(self):
            if self.ser is not None:
                try:
                    self.ser.close()
                except Exception:
                    pass
            self.ser = None

        # --- scan pump ---
        def _publish_scan(self, ranges, intensities, speed_deg_s):
            scan_time = (360.0 / speed_deg_s) if speed_deg_s else 0.1
            msg = LaserScan()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = self.frame_id
            msg.angle_min = self.assembler.angle_min
            msg.angle_increment = self.assembler.angle_increment
            msg.angle_max = (msg.angle_min + msg.angle_increment
                             * (len(ranges) - 1))
            msg.time_increment = scan_time / len(ranges)
            msg.scan_time = scan_time
            msg.range_min = self.assembler.range_min_m
            msg.range_max = self.assembler.range_max_m
            msg.ranges = [float(r) for r in ranges]
            msg.intensities = [float(i) for i in intensities]
            self.pub_scan.publish(msg)
            self._scans += 1
            if self._scans == 1:
                valid = sum(1 for r in ranges if math.isfinite(r))
                self.get_logger().info(
                    f"first D500 scan: {valid}/{len(ranges)} bins "
                    f"valid, speed={speed_deg_s}deg/s")

        def _tick(self):
            if self.ser is None:
                if time.monotonic() >= self._next_retry:
                    self._start()
                return
            try:
                waiting = self.ser.in_waiting
                data = self.ser.read(min(waiting, 16384)) \
                    if waiting else b""
            except Exception as exc:
                self._stop()
                self._fail(f"serial dropped: {exc}")
                return
            now = time.monotonic()
            if data:
                for packet in self.parser.feed(data):
                    self._last_packet = now
                    if packet.speed_deg_s:
                        self._speed_deg_s = packet.speed_deg_s
                    done = self.assembler.add_packet(packet)
                    if done is not None:
                        self._publish_scan(*done)
            if now - self._last_packet > self.stale_s:
                self._stop()
                self._fail(
                    f"no packets on {self.port} @ {self.baud} "
                    f"(spinning? wrong port/baud? ls -l "
                    f"/dev/ttyUSB* /dev/serial/by-id/)")

        def destroy_node(self):
            self._stop()
            return super().destroy_node()


def main(args=None):
    if rclpy is None:
        raise SystemExit("rclpy not available")
    rclpy.init(args=args)
    node = LidarNode()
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
