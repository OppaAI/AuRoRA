"""oak_node: OAK-D (DepthAI v3) color + stereo depth + cliff + YOLO.

Publishes:
  /oak/color/image_raw  sensor_msgs/Image, annotated with YOLO boxes
                        when detection overlay is on (rgb8), else bgr8
  /oak/depth/image_raw  sensor_msgs/Image 16UC1, mm, aligned to color
  /oak/cliff            std_msgs/Bool, drop suspected (oak_core;
                        safety_node gates forward motion on it)
  /oak/status           std_msgs/String, e.g. "booted usb=SUPER
                        yolo=yolov8n..." / "not-ready: <reason>"
  /person_detection     std_msgs/String JSON {"detections": [...]},
                        each {label, confidence, bearing_deg,
                        distance_m, xmin..ymax}. Feeds find_master
                        (approach/stop) and narrate_node.

YOLO (person etc.) runs on the Myriad X VPU: a plain
NeuralNetwork node loads the yolov8n blob, and a DetectionParser
with runOnHost=True decodes the tensors on the Jetson CPU.
SpatialDetectionNetwork on-device plus stereo at 15 fps crashes
the OAK-D Lite (SIPP OOM / heap corruption, verified on hardware
2026-12-19), so the parser stays host-side. Distances come from
the stereo depth frame inside each bbox; bearings from the color
camera intrinsics. Median filter is OFF for the same SIPP memory
reason (bench-verified: median-on crashes stereo whenever the NN
shares the pipeline).

Low-res color (416x416 @ yolo_fps) feeds the NN, full 640x400 @
fps feeds the WebUI video; depth at 640x400. DepthAI is imported
lazily: missing package/device/boot failure logs a warning,
publishes not-ready, and retries instead of crashing the launch.
A dropped device (no frames for stale_s) tears down and
reconnects.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import Image
    from std_msgs.msg import Bool, String
except ImportError:                       # unit tests without ROS
    rclpy = None

from .oak_core import build_detections, cliff_check, pack_image

YOLO_BLOB_CANDIDATES = (
    Path.home() / "AGi-dev" / "eric" / "models"
    / "yolov8n_openvino_2022.1_4shave.blob",
    Path.home() / "AuRoRA" / "models"
    / "yolov8n_openvino_2022.1_4shave.blob",
)


def find_yolo_blob(configured=""):
    """Configured path, $YOLO_BLOB, or a known Jetson location."""
    for raw in (configured, os.environ.get("YOLO_BLOB", "")):
        if raw and Path(raw).expanduser().exists():
            return str(Path(raw).expanduser())
    for cand in YOLO_BLOB_CANDIDATES:
        if cand.exists():
            return str(cand)
    return None


def draw_detections(frame, detections):
    """BGR numpy frame (HxWx3) + detections -> RGB frame with boxes.

    Needs PIL; returns the input unchanged if PIL or a numpy
    conversion is unavailable. Boxes are drawn in RGB space on the
    RGB copy, so the caller publishes rgb8.
    """
    try:
        from PIL import Image as PILImage
        from PIL import ImageDraw
    except ImportError:
        return frame, "bgr8"
    try:
        height, width = frame.shape[0], frame.shape[1]
        img = PILImage.fromarray(frame[:, :, ::-1]        # BGR -> RGB
                                 ).convert("RGB")
        draw = ImageDraw.Draw(img)
        for det in detections:
            x0 = int(det["xmin"] * width)
            y0 = int(det["ymin"] * height)
            x1 = int(det["xmax"] * width)
            y1 = int(det["ymax"] * height)
            color = (255, 60, 60) if det["label"] == "person" \
                else (80, 255, 80)
            draw.rectangle([x0, y0, x1, y1], outline=color, width=2)
            label = det["label"]
            if det.get("distance_m") is not None:
                label += f" {det['distance_m']:.1f}m"
            draw.text((x0 + 2, max(0, y0 - 12)), label, fill=color)
        import numpy as np
        return np.ascontiguousarray(np.asarray(img)), "rgb8"
    except Exception:
        return frame, "bgr8"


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
            self.declare_parameter("yolo_enabled", True)
            self.declare_parameter("yolo_blob", "")
            self.declare_parameter("yolo_size", 416)
            self.declare_parameter("yolo_fps", 5.0)
            self.declare_parameter("yolo_confidence", 0.5)
            self.declare_parameter("draw_detections", True)
            self.declare_parameter("hfov_deg", 71.0)

            p = lambda name: self.get_parameter(name).value
            self.color_size = (int(p("color_width")), int(p("color_height")))
            self.depth_size = (int(p("depth_width")), int(p("depth_height")))
            self.fps = max(1.0, float(p("fps")))
            self.frame_id = str(p("frame_id"))
            self.retry_s = max(1.0, float(p("retry_s")))
            self.stale_s = max(0.5, float(p("stale_s")))
            self.cliff_far_mm = int(p("cliff_far_mm"))
            self.cliff_min_valid = float(p("cliff_min_valid_frac"))
            self.yolo_enabled = bool(p("yolo_enabled"))
            self.yolo_blob = find_yolo_blob(str(p("yolo_blob") or ""))
            self.yolo_size = int(p("yolo_size"))
            self.yolo_fps = max(1.0, float(p("yolo_fps")))
            self.yolo_confidence = float(p("yolo_confidence"))
            self.draw_detections = bool(p("draw_detections"))
            self.hfov_deg = float(p("hfov_deg"))

            self.pub_color = self.create_publisher(
                Image, "/oak/color/image_raw", 5)
            self.pub_depth = self.create_publisher(
                Image, "/oak/depth/image_raw", 5)
            self.pub_cliff = self.create_publisher(Bool, "/oak/cliff", 5)
            self.pub_status = self.create_publisher(String, "/oak/status", 5)
            self.pub_detections = self.create_publisher(
                String, "/person_detection", 5)

            self.pipeline = None
            self.color_q = None
            self.depth_q = None
            self.yolo_q = None
            self.intrinsics = None
            self._next_retry = 0.0
            self._last_frame = 0.0
            self._status = ""
            self._frames = 0
            self._depth_frame = None
            self._detections = []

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
                # Median is a SIPP memory hog on the Lite; off is
                # what lets NN + depth share the pipeline.
                stereo.initialConfig.setMedianFilter(
                    dai.MedianFilter.MEDIAN_OFF)
                stereo.setDepthAlign(dai.CameraBoardSocket.CAM_A)
                stereo.setOutputSize(*self.depth_size)
                # STRETCH (not the default CROP): the full sensor
                # frame scaled to 640x400, so the WebUI feed shows
                # the whole scene instead of a zoomed centre crop.
                color_out = color.requestOutput(
                    self.color_size, type=dai.ImgFrame.Type.BGR888p,
                    fps=self.fps, resizeMode=dai.ImgResizeMode.STRETCH)
                left.requestOutput(self.depth_size, fps=self.fps).link(
                    stereo.left)
                right.requestOutput(self.depth_size, fps=self.fps).link(
                    stereo.right)
                self.color_q = color_out.createOutputQueue(
                    maxSize=1, blocking=False)
                self.depth_q = stereo.depth.createOutputQueue(
                    maxSize=1, blocking=False)
                yolo_note = "yolo=off"
                self.yolo_q = None
                if self.yolo_enabled and self.yolo_blob:
                    size = self.yolo_size
                    # STRETCH to match the color frame mapping, so
                    # normalized bbox coords line up with depth.
                    color_lo = color.requestOutput(
                        (size, size), type=dai.ImgFrame.Type.BGR888p,
                        fps=self.yolo_fps,
                        resizeMode=dai.ImgResizeMode.STRETCH)
                    nn = pipeline.create(dai.node.NeuralNetwork)
                    nn.setBlobPath(self.yolo_blob)
                    nn.setNumInferenceThreads(2)
                    parser = pipeline.create(dai.node.DetectionParser)
                    parser.setBlobPath(self.yolo_blob)
                    parser.setNNFamily(dai.DetectionNetworkType.YOLO)
                    parser.setNumClasses(80)
                    parser.setCoordinateSize(4)
                    parser.setAnchors([
                        10, 13, 16, 30, 33, 23,
                        30, 61, 62, 45, 59, 119,
                        116, 90, 156, 198, 373, 326])
                    parser.setAnchorMasks({
                        "side52": [0, 1, 2],
                        "side26": [3, 4, 5],
                        "side13": [6, 7, 8]})
                    parser.setIouThreshold(0.5)
                    parser.setConfidenceThreshold(self.yolo_confidence)
                    parser.setRunOnHost(True)
                    color_lo.link(nn.input)
                    nn.out.link(parser.input)
                    self.yolo_q = parser.out.createOutputQueue(
                        maxSize=2, blocking=False)
                    yolo_note = f"yolo={Path(self.yolo_blob).name}"
                elif self.yolo_enabled:
                    self.get_logger().warn(
                        "yolo_blob not found (set yolo_blob param or "
                        "YOLO_BLOB); running color+depth only")
                try:
                    self.intrinsics = pipeline.getCalibrationData() \
                        .getCameraIntrinsics(
                            dai.CameraBoardSocket.CAM_A, *self.color_size)
                except Exception:
                    self.intrinsics = None
                pipeline.start()
                device = pipeline.getDefaultDevice()
                usb = str(device.getUsbSpeed()).split(".")[-1]
                self.pipeline = pipeline
                self._last_frame = time.monotonic()
                self._set_status(f"booted usb={usb} {yolo_note}")
                self.get_logger().info(
                    f"OAK-D booted usb={usb} color={self.color_size} "
                    f"depth={self.depth_size} fps={self.fps:g} {yolo_note}")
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
            self.yolo_q = None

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
                yolo = self.yolo_q.tryGet() if self.yolo_q else None
            except Exception as exc:
                self._stop()
                self._fail(f"device dropped: {exc}")
                return
            now = time.monotonic()
            if depth is not None:
                frame = depth.getCvFrame()
                self._depth_frame = frame
                self._publish_image(self.pub_depth, frame, "16UC1")
                cliff, _median, _frac = cliff_check(
                    frame, far_mm=self.cliff_far_mm,
                    min_valid_frac=self.cliff_min_valid)
                self.pub_cliff.publish(Bool(data=bool(cliff)))
                self._last_frame = now
                self._frames += 1
                if self._frames == 1:
                    self.get_logger().info("first OAK-D depth frame")
            if yolo is not None:
                self._detections = build_detections(
                    yolo.detections, self._depth_frame, self.intrinsics,
                    self.hfov_deg, self.yolo_confidence)
                self.pub_detections.publish(String(data=json.dumps(
                    {"detections": self._detections})))
            if color is not None:
                frame = color.getCvFrame()
                encoding = "bgr8"
                if self.draw_detections and self._detections:
                    frame, encoding = draw_detections(
                        frame, self._detections)
                self._publish_image(self.pub_color, frame, encoding)
                self._last_frame = now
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
