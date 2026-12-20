"""Find-master mission node: look around, stop in front of master,
sweep and describe him. State machine in find_master_core (pure).

Topics:
  in  find_master       std_msgs/Bool   true start, false cancel
  in  find_master_cancel std_msgs/Empty cancel
  in  person_detection  std_msgs/String JSON {label, confidence,
                        bearing_deg, distance_m} (or list /
                        {"detections": [...]}) — YOLO publisher TODO,
                        none exists yet; also accepted on
                        oakd/detections (sensors.yaml topic name)
  in  nearest_obstacle_m std_msgs/Float32 fallback stop distance
  in  /oak/cliff        std_msgs/Bool drop hazard (wander won't
                        drive forward into a cliff)
  in  pantilt_state     geometry_msgs/Vector3 labels VLM frames
  in  camera_frame      std_msgs/String base64 frame for the VLM;
                        TODO publish OAK-D / pan-tilt frames here,
                        unwired today so frame may be null
  in  reasoner_suggestion std_msgs/String JSON, description field
  out look_around       std_msgs/Bool   pan-tilt sweep
  out cmd_vel_raw       geometry_msgs/Twist — ONLY velocity output;
                        safety_node gates it to cmd_vel_safe
  out say               std_msgs/String speech_node speaks it
  out reasoner_context  std_msgs/String JSON {task: describe, ...}
  out find_master_state std_msgs/String current state, for echo
All thresholds/timeouts are ROS parameters (see FindMasterParams).
"""
import json
import time

from .find_master_core import (FindMaster, FindMasterParams,
                               parse_person_detection)

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import Twist, Vector3
    from std_msgs.msg import Bool, Empty, Float32, String
except ImportError:
    rclpy = None

if rclpy:
    class FindMasterNode(Node):
        def __init__(self):
            super().__init__("find_master_node")
            defaults = FindMasterParams()
            for name in vars(defaults):
                self.declare_parameter(name, getattr(defaults, name))
            params = FindMasterParams(**{
                name: self.get_parameter(name).value
                for name in vars(defaults)})
            self.machine = FindMaster(params)
            self.pub_look = self.create_publisher(Bool, "look_around", 10)
            self.pub_vel = self.create_publisher(Twist, "cmd_vel_raw", 10)
            self.pub_say = self.create_publisher(String, "say", 10)
            self.pub_ctx = self.create_publisher(
                String, "reasoner_context", 10)
            self.pub_state = self.create_publisher(
                String, "find_master_state", 10)
            self.create_subscription(Bool, "find_master",
                                     self.on_trigger, 10)
            self.create_subscription(Empty, "find_master_cancel",
                                     self.on_cancel, 10)
            self.create_subscription(String, "person_detection",
                                     self.on_detection, 10)
            self.create_subscription(String, "oakd/detections",
                                     self.on_detection, 10)
            self.create_subscription(Float32, "nearest_obstacle_m",
                                     self.on_nearest, 10)
            self.create_subscription(Bool, "/oak/cliff",
                                     self.on_cliff, 10)
            self.create_subscription(Vector3, "pantilt_state",
                                     self.on_pantilt, 10)
            self.create_subscription(String, "camera_frame",
                                     self.on_frame, 10)
            self.create_subscription(String, "reasoner_suggestion",
                                     self.on_reply, 10)
            self.create_timer(0.1, self.tick)
            self.pub_state.publish(String(data="IDLE"))

        def _run(self, actions):
            for a in actions:
                kind = a["type"]
                if kind == "look_around":
                    self.pub_look.publish(Bool(data=True))
                elif kind == "velocity":
                    msg = Twist()
                    msg.linear.x = a["linear_x"]
                    msg.angular.z = a["angular_z"]
                    self.pub_vel.publish(msg)
                elif kind == "say":
                    self.pub_say.publish(String(data=a["text"]))
                elif kind == "reasoner_context":
                    self.pub_ctx.publish(
                        String(data=json.dumps(a["context"])))
                elif kind == "state":
                    self.get_logger().info(f"find_master: {a['state']}")
                    self.pub_state.publish(String(data=a["state"]))

        def on_trigger(self, msg):
            now = time.monotonic()
            self._run(self.machine.start(now) if msg.data
                      else self.machine.cancel(now))

        def on_cancel(self, msg):
            self._run(self.machine.cancel(time.monotonic()))

        def on_detection(self, msg):
            det = parse_person_detection(
                msg.data, self.machine.p.min_confidence)
            self._run(self.machine.on_detection(det, time.monotonic()))

        def on_nearest(self, msg):
            self.machine.on_nearest(msg.data)

        def on_cliff(self, msg):
            self.machine.on_cliff(msg.data)

        def on_pantilt(self, msg):
            self.machine.pantilt = {"pan_deg": msg.x, "tilt_deg": msg.y}

        def on_frame(self, msg):
            self.machine.frame = msg.data or None

        def on_reply(self, msg):
            self._run(self.machine.on_reasoner_reply(
                msg.data, time.monotonic()))

        def tick(self):
            self._run(self.machine.tick(time.monotonic()))


def main():
    if rclpy is None:
        raise SystemExit("rclpy required (ROS 2 Jazzy)")
    rclpy.init()
    rclpy.spin(FindMasterNode())
    rclpy.shutdown()
