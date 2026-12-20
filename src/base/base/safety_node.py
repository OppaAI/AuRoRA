"""ROS 2 safety node: cmd_vel_raw -> gate -> cmd_vel_safe.

Subscribes LaserScan, tracks nearest range in the front arc
(+/-45 deg), and /oak/cliff (drop suspected from the OAK-D lower
depth band): cliff blocks forward motion but allows turning and
reverse so the robot can back away from an edge.
"""
import time

try:
    import rclpy
    from rclpy.node import Node
    from geometry_msgs.msg import Twist
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import Bool
except ImportError:  # allows import in tests without ROS
    rclpy = None

from .safety_core import Velocity, gate, nearest_in_front_arc

if rclpy:

    class SafetyNode(Node):
        def __init__(self):
            super().__init__("safety_node")
            self.nearest = None
            self.scan_time = None
            self.cliff = False
            self.cliff_time = None
            self.pub = self.create_publisher(Twist, "cmd_vel_safe", 10)
            self.create_subscription(LaserScan, "scan", self.on_scan, 10)
            self.create_subscription(Twist, "cmd_vel_raw", self.on_cmd, 10)
            self.create_subscription(Bool, "/oak/cliff", self.on_cliff, 10)

        def on_scan(self, msg):
            self.nearest = nearest_in_front_arc(
                msg.ranges, msg.angle_min, msg.angle_increment,
                msg.range_min, msg.range_max)
            self.scan_time = self.get_clock().now()

        def on_cliff(self, msg):
            self.cliff = bool(msg.data)
            self.cliff_time = time.monotonic()

        def on_cmd(self, msg):
            age = 999.0
            if self.scan_time is not None:
                age = (self.get_clock().now()
                       - self.scan_time).nanoseconds / 1e9
            # Cliff is only trusted while fresh; a stale True would
            # pin the robot forever if oak_node died mid-true.
            cliff = self.cliff and self.cliff_time is not None and \
                time.monotonic() - self.cliff_time < 2.0
            out = gate(Velocity(msg.linear.x, msg.angular.z),
                       self.nearest, age, cliff=cliff)
            twist = Twist()
            twist.linear.x = out.linear_x
            twist.angular.z = out.angular_z
            self.pub.publish(twist)


def main():
    rclpy.init()
    rclpy.spin(SafetyNode())
    rclpy.shutdown()
