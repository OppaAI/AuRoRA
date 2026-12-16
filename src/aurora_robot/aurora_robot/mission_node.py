"""Mission YAML -> Nav2 NavigateToPose action. Hardware verify pending."""
import pathlib
try:
    import yaml
except ImportError: yaml=None
from .mission_core import plan_steps, yaw_to_quat
def load_mission(path):
    if yaml is None: raise RuntimeError("pyyaml required")
    return yaml.safe_load(pathlib.Path(path).read_text())
try:
    import rclpy
    from rclpy.node import Node
    from rclpy.action import ActionClient
    from nav2_msgs.action import NavigateToPose
    from geometry_msgs.msg import PoseStamped
except ImportError: rclpy=None
if rclpy:
    class MissionNode(Node):
        def __init__(self, mission_path=None):
            if mission_path is None:
                from ament_index_python.packages import get_package_share_directory
                mission_path = str(pathlib.Path(
                    get_package_share_directory("aurora_robot"))
                    / "missions" / "home.yaml")
            super().__init__("mission_node")
            self.steps=plan_steps(load_mission(mission_path)); self.i=0
            self.client=ActionClient(self,NavigateToPose,"navigate_to_pose")
            self.create_timer(1.0,self.next_step)
        def next_step(self):
            if self.i>=len(self.steps): return
            step=self.steps[self.i]; self.i+=1
            if step["type"]=="wait": return
            goal=NavigateToPose.Goal(); pose=PoseStamped()
            pose.header.frame_id="map"
            pose.pose.position.x,pose.pose.position.y=step["x"],step["y"]
            q=yaw_to_quat(step["yaw"])
            pose.pose.orientation.z,pose.pose.orientation.w=q[2],q[3]
            goal.pose=pose; self.client.wait_for_server()
            self.client.send_goal_async(goal)
def main():
    rclpy.init(); rclpy.spin(MissionNode()); rclpy.shutdown()
