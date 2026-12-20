"""narrate_node: speak what the robot sees every short distance.

 in  person_detection  std_msgs/String JSON detections (oak_node)
 in  cmd_vel_safe      geometry_msgs/Twist, travel integrator
 in  nearest_obstacle_m std_msgs/Float32 LiDAR hazard
 in  /oak/cliff        std_msgs/Bool drop hazard
out  say               std_msgs/String spoken sentence
                       (speech_node speaks it)

Every `speak_distance_m` of travel (robots publish cmd_vel_safe,
so travel is known even without odometry) one sentence is spoken:
"I see person 2.2 meters to the left, obstacle 1.0 meters ahead."
Cliff or a close obstacle warns immediately instead of waiting
for the distance gate. Nothing here drives; `say` only.
"""
import time

from .narrate_core import NarrateParams, Narrator

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import Twist
    from std_msgs.msg import Bool, Float32, String
except ImportError:
    rclpy = None

if rclpy:
    class NarrateNode(Node):
        def __init__(self):
            super().__init__("narrate_node")
            defaults = NarrateParams()
            for name in vars(defaults):
                self.declare_parameter(name, getattr(defaults, name))
            params = NarrateParams(**{
                name: self.get_parameter(name).value
                for name in vars(defaults)})
            self.narrator = Narrator(params)
            self.pub_say = self.create_publisher(String, "say", 10)
            self.create_subscription(String, "person_detection",
                                     self.on_detection, 10)
            self.create_subscription(Twist, "cmd_vel_safe",
                                     self.on_vel, 10)
            self.create_subscription(Float32, "nearest_obstacle_m",
                                     self.on_nearest, 10)
            self.create_subscription(Bool, "/oak/cliff",
                                     self.on_cliff, 10)
            self.create_timer(0.2, self.tick)

        def on_detection(self, msg):
            self.narrator.on_detection(msg.data)

        def on_vel(self, msg):
            self.narrator.on_vel(msg.linear.x)

        def on_nearest(self, msg):
            self.narrator.on_nearest(msg.data)

        def on_cliff(self, msg):
            self.narrator.on_cliff(msg.data)

        def tick(self):
            text = self.narrator.tick(time.monotonic())
            if text:
                self.pub_say.publish(String(data=text))
                self.get_logger().info(f"narrate: {text}")


def main():
    if rclpy is None:
        raise SystemExit("rclpy required (ROS 2 Jazzy)")
    rclpy.init()
    rclpy.spin(NarrateNode())
    rclpy.shutdown()
