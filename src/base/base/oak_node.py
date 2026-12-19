"""oak_node: OAK-D (DepthAI v3) color + stereo depth + cliff flag.

Publishes:
  /oak/color/image_raw  sensor_msgs/Image bgr8
  /oak/depth/image_raw  sensor_msgs/Image 16UC1, mm, aligned to color
  /oak/cliff            std_msgs/Bool, drop suspected (see oak_core;
                        publish-only, NOT wired into safety_node yet,
                        thresholds untuned)
  /oak/status           std_msgs/String, e.g. "booted usb=SUPER" /
                        "not-ready: <reason>"

DepthAI is imported lazily: missing package, missing device, or a
boot failure logs a warning, publishes not-ready, and retries every
retry_s seconds instead of crashing the launch.  A dropped device
(no frames for stale_s) tears the pipeline down and reconnects.
"""
from __future__ import annotations

import time

try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import Image
    from std_msgs.msg import Bool, String
except ImportError:                       # unit tests without ROS
    rclpy = None

from .oak_core import cliff_check, pack_image

if rclpy:
    class OakNode(Node):
        def __init__(self):
            super().__init__("oak_node")
            self.declare_parameter("color_width", 640)
            self.declare_parameter("color_height", 400)
            self.declare_parameter("depth_width", 640)
            self.declare_parameter("depth_height", 400)
            self.declare_parameter("fps", 15.0)
            self.declare_parameter("frame_id", "oak_link")
            self.declare_parameter("retry_s", 8.0)
            self.declare_parameter("stale_s", 3.0)
            self.declare_parameter("cliff_far_mm", 1500)
            self.declare_parameter("cliff_min_valid_frac", 0.25)

            p = lambda name: self.get_parameter(name).value
            self.color_size = (int(p("color_width")), int(p("color_height")))
            self.depth_size = (int(p("depth_width")), int(p("depth_height")))
            self.fps = max(1.0, float(p("fps")))
            self.frame_id = str(p("frame_id"))
            self.retry_s = max(1.0, float(p("retry_s")))
            self.stale_s = max(0.5, float(p("stale_s")))
            self.cliff_far_mm = int(p("cliff_far_mm"))
            self.cliff_min_valid = float(p("cliff_min_valid_frac"))

            self.pub_color = self.create_publisher(
                Image, "/oak/color/image_raw", 5)
            self.pub_depth = self.create_publisher(
                Image, "/oak/depth/image_raw", 5)
            self.pub_cliff = self.create_publisher(Bool, "/oak/cliff", 5)
            self.pub_status = self.create_publisher(String, "/oak/status", 5)

            self.pipeline = None
            self.color_q = None
            self.depth_q = None
            self._next_retry = 0.0
            self._last_frame = 0.0
            self._status = ""
            self._frames = 0

            self._set_status("not-ready: starting")
            self.create_timer(1.0 / self.fps, self._tick)
            self.create_timer(1.0, self._status_tick)
            self._start()

        # --- status ---
        def _set_status(self, text):
            if text != self._status:
                self._status = text
                self.pub_status.publish(String(data=text))

        def _status_tick(self):
            # Republish so late subscribers / echo see current state.
            self.pub_status.publish(String(data=self._status))

        # --- pipeline lifecycle ---
        def _start(self) -> bool:
            try:
                import depthai as dai
            except ImportError as exc:
                return self._fail(f"depthai not installed: {exc}")
            try:
                pipeline = dai.Pipeline()
                color = pipeline.create(dai.node.Camera).build(
                    dai.CameraBoardSocket.CAM_A, sensorFps=self.fps)
                left = pipeline.create(dai.node.Camera).build(
                    dai.CameraBoardSocket.CAM_B, sensorFps=self.fps)
                right = pipeline.create(dai.node.Camera).build(
                    dai.CameraBoardSocket.CAM_C, sensorFps=self.fps)
                stereo = pipeline.create(dai.node.StereoDepth)
                stereo.setDefaultProfilePreset(
                    dai.node.StereoDepth.PresetMode.DEFAULT)
                stereo.setDepthAlign(dai.CameraBoardSocket.CAM_A)
                stereo.setOutputSize(*self.depth_size)
                color_out = color.requestOutput(
                    self.color_size, type=dai.ImgFrame.Type.BGR888p,
                    fps=self.fps)
                left.requestOutput(self.depth_size, fps=self.fps).link(
                    stereo.left)
                right.requestOutput(self.depth_size, fps=self.fps).link(
                    stereo.right)
                self.color_q = color_out.createOutputQueue(
                    maxSize=1, blocking=False)
                self.depth_q = stereo.depth.createOutputQueue(
                    maxSize=1, blocking=False)
                pipeline.start()
                device = pipeline.getDefaultDevice()
                usb = str(device.getUsbSpeed()).split(".")[-1]
                self.pipeline = pipeline
                self._last_frame = time.monotonic()
                self._set_status(f"booted usb={usb}")
                self.get_logger().info(
                    f"OAK-D booted usb={usb} color={self.color_size} "
                    f"depth={self.depth_size} fps={self.fps:g}")
                return True
            except Exception as exc:      # never kill the robot
                self._stop()
                return self._fail(f"{type(exc).__name__}: {exc}")

        def _fail(self, reason) -> bool:
            self._next_retry = time.monotonic() + self.retry_s
            self._set_status(f"not-ready: {reason}")
            self.pub_cliff.publish(Bool(data=True))
            self.get_logger().warn(
                f"OAK-D unavailable ({reason}); retry in {self.retry_s:g}s")
            return False

        def _stop(self):
            if self.pipeline is not None:
                try:
                    self.pipeline.stop()
                except Exception:
                    pass
            self.pipeline = None
            self.color_q = None
            self.depth_q = None

        # --- frame pump ---
        def _publish_image(self, pub, frame, encoding):
            height, width, step, data = pack_image(frame, encoding)
            msg = Image()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = self.frame_id
            msg.height, msg.width = height, width
            msg.encoding = encoding
            msg.is_bigendian = 0
            msg.step = step
            msg.data = data
            pub.publish(msg)

        def _tick(self):
            if self.pipeline is None:
                if time.monotonic() >= self._next_retry:
                    self._start()
                return
            try:
                color = self.color_q.tryGet()
                depth = self.depth_q.tryGet()
            except Exception as exc:
                self._stop()
                self._fail(f"device dropped: {exc}")
                return
            now = time.monotonic()
            if color is not None:
                self._publish_image(
                    self.pub_color, color.getCvFrame(), "bgr8")
                self._last_frame = now
            if depth is not None:
                frame = depth.getCvFrame()
                self._publish_image(self.pub_depth, frame, "16UC1")
                cliff, _median, _frac = cliff_check(
                    frame, far_mm=self.cliff_far_mm,
                    min_valid_frac=self.cliff_min_valid)
                self.pub_cliff.publish(Bool(data=bool(cliff)))
                self._last_frame = now
                self._frames += 1
                if self._frames == 1:
                    self.get_logger().info("first OAK-D depth frame")
            if now - self._last_frame > self.stale_s:
                self._stop()
                self._fail("no frames (device dropped?)")

        def destroy_node(self):
            self._stop()
            return super().destroy_node()


def main(args=None):
    if rclpy is None:
        raise SystemExit("rclpy not available")
    rclpy.init(args=args)
    node = OakNode()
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
