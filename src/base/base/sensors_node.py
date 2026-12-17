"""D500 LiDAR /scan + OAK-D depth/image/YOLO topics. Stub drivers.

Topics: /scan LaserScan, /oakd/depth, /oakd/image, /oakd/detections.
Real drivers: TODO install D500 + depthai ROS packages on Jetson,
verify topic names. This node republishes nearest obstacle + stale flag.
"""
try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import Float32, Bool
except ImportError:
    rclpy=None
from .sensors_core import SensorState
if rclpy:
    class SensorsNode(Node):
        def __init__(self):
            super().__init__("sensors_node"); self.state=SensorState()
            self.declare_parameter("scan_topic","/scan")
            self.declare_parameter("max_sensor_age_s",0.5)
            self.max_age=float(self.get_parameter("max_sensor_age_s").value)
            self.pub_near=self.create_publisher(Float32,"nearest_obstacle_m",10)
            self.pub_fresh=self.create_publisher(Bool,"sensors_fresh",10)
            self.create_subscription(LaserScan,
                self.get_parameter("scan_topic").value,self.on_scan,10)
            self.create_timer(0.1,self.tick)
        def on_scan(self,msg): self.state.update_scan(msg.ranges)
        def tick(self):
            self.pub_fresh.publish(Bool(data=self.state.fresh(self.max_age)))
            if self.state.nearest_m is not None:
                self.pub_near.publish(Float32(data=float(self.state.nearest_m)))
def main():
    rclpy.init(); rclpy.spin(SensorsNode()); rclpy.shutdown()
