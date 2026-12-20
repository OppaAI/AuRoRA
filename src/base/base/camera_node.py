"""camera_node: USB pan-tilt camera -> /pantilt/image/compressed (JPEG).

The robot's USB pan-tilt camera (Xitech, /dev/video0) outputs MJPEG.  This node
decodes it with GStreamer, normalises to a fixed RGB size, re-encodes
JPEG and publishes sensor_msgs/CompressedImage.  The WebUI shows it on
the camera page and republishes base64 JPEG on /camera_frame (1 Hz),
which is what find-master describe and hwtest step 13 (cam_cosmos)
consume.

If the camera is missing the node logs a warning and retries every
few seconds; the robot runs fine without it.
"""
from __future__ import annotations

import time

from rclpy.node import Node
from sensor_msgs.msg import CompressedImage

RETRY_S = 5.0


class CameraNode(Node):
    """GStreamer capture loop publishing JPEG frames."""

    def __init__(self):
        super().__init__("camera_node")
        self.declare_parameter("device", "/dev/video0")
        self.declare_parameter("width", 640)
        self.declare_parameter("height", 480)
        self.declare_parameter("fps", 5.0)
        self.declare_parameter("topic", "/pantilt/image/compressed")
        self.declare_parameter("jpeg_quality", 80)
        self.declare_parameter("frame_id", "oakd")

        self.device = str(self.get_parameter("device").value)
        self.width = int(self.get_parameter("width").value)
        self.height = int(self.get_parameter("height").value)
        self.fps = max(0.5, float(self.get_parameter("fps").value))
        self.jpeg_quality = int(self.get_parameter("jpeg_quality").value)
        self.frame_id = str(self.get_parameter("frame_id").value)

        topic = str(self.get_parameter("topic").value)
        self.pub = self.create_publisher(CompressedImage, topic, 5)
        self.pipeline = None
        self.sink = None
        self._next_retry = 0.0
        self._frames = 0

        self.create_timer(1.0 / self.fps, self._tick)
        self._start()

    # --- pipeline ---
    def _start(self) -> bool:
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            launch = (
                "v4l2src device={dev} ! jpegdec ! videoconvert ! "
                "videoscale ! video/x-raw,format=RGB,width={w},height={h} ! "
                "jpegenc quality={q} ! appsink name=sink"
            ).format(dev=self.device, w=self.width, h=self.height,
                     q=self.jpeg_quality)
            pipeline = Gst.parse_launch(launch)
            sink = pipeline.get_by_name("sink")
            if sink is None:
                raise RuntimeError("appsink missing from pipeline")
            sink.set_property("emit-signals", False)
            sink.set_property("sync", False)
            sink.set_property("max-buffers", 2)
            sink.set_property("drop", True)
            if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("pipeline failed to start")
            self.pipeline = pipeline
            self.sink = sink
            self.get_logger().info(
                "camera ready: {} {}x{} @ ~{:.0f}fps -> {}".format(
                    self.device, self.width, self.height, self.fps,
                    self.get_parameter("topic").value))
            return True
        except Exception as exc:                      # never kill the robot
            self.pipeline = None
            self.sink = None
            self._next_retry = time.monotonic() + RETRY_S
            self.get_logger().warn("camera unavailable: {}: {}".format(
                type(exc).__name__, exc))
            return False

    def _stop(self) -> None:
        if self.pipeline is not None:
            try:
                from gi.repository import Gst
                self.pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass
            self.pipeline = None
            self.sink = None

    # --- frame pump ---
    def _tick(self) -> None:
        if self.pipeline is None:
            if time.monotonic() >= self._next_retry:
                self._start()
            return
        sample = self.sink.emit("pull-sample")
        if sample is None:
            return
        buffer = sample.get_buffer()
        ok, info = buffer.map(0)  # Gst.MapFlags.READ == 0
        if not ok:
            return
        try:
            data = bytes(info.data)
        finally:
            buffer.unmap(info)
        if not data:
            return
        msg = CompressedImage()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = self.frame_id
        msg.format = "jpeg"
        msg.data = data
        self.pub.publish(msg)
        self._frames += 1
        if self._frames == 1:
            self.get_logger().info(
                "first frame published ({} bytes)".format(len(data)))

    def destroy_node(self):
        self._stop()
        return super().destroy_node()


def main(args=None):
    import rclpy
    rclpy.init(args=args)
    node = CameraNode()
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
