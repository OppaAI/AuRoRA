"""Mission YAML -> Nav2 NavigateToPose, one step at a time.

Sequencing lives in mission_core.MissionSequencer: the next step is
sent only after Nav2 reports the previous goal's result, and wait
steps actually wait. A failed/rejected goal stops the mission.
Hardware verify pending.
"""
import pathlib
import time
try:
    import yaml
except ImportError:
    yaml = None
from .mission_core import MissionSequencer, plan_steps, yaw_to_quat


def load_mission(path):
    if yaml is None:
        raise RuntimeError("pyyaml required")
    return yaml.safe_load(pathlib.Path(path).read_text())


try:
    import rclpy
    from rclpy.node import Node
    from rclpy.action import ActionClient
    from nav2_msgs.action import NavigateToPose
    from geometry_msgs.msg import PoseStamped
except ImportError:
    rclpy = None

if rclpy:
    class MissionNode(Node):
        def __init__(self, mission_path=None):
            if mission_path is None:
                from ament_index_python.packages import get_package_share_directory
                mission_path = str(pathlib.Path(
                    get_package_share_directory("base"))
                    / "missions" / "home.yaml")
            super().__init__("mission_node")
            self.seq = MissionSequencer(plan_steps(load_mission(mission_path)))
            self.client = ActionClient(self, NavigateToPose, "navigate_to_pose")
            self.create_timer(0.5, self.tick)

        def tick(self):
            action = self.seq.poll(time.monotonic())
            if action is None:
                return
            if action["type"] == "done":
                self.get_logger().info("mission done")
                return
            if action["type"] == "wait":
                self.get_logger().info(f"waiting {action['seconds']}s")
                return
            goal = NavigateToPose.Goal()
            pose = PoseStamped()
            pose.header.frame_id = "map"
            pose.pose.position.x, pose.pose.position.y = action["x"], action["y"]
            q = yaw_to_quat(action["yaw"])
            pose.pose.orientation.z, pose.pose.orientation.w = q[2], q[3]
            goal.pose = pose
            self.get_logger().info(f"go {action['place']}")
            if not self.client.wait_for_server(timeout_sec=5.0):
                self.seq.goal_finished(False, "Nav2 action server unavailable")
                self.get_logger().error("mission failed: no Nav2 server")
                return
            future = self.client.send_goal_async(goal)
            future.add_done_callback(self._goal_response)

        def _goal_response(self, future):
            handle = future.result()
            if handle is None or not handle.accepted:
                self.seq.goal_finished(False, "goal rejected")
                self.get_logger().error("mission failed: goal rejected")
                return
            handle.get_result_async().add_done_callback(self._goal_result)

        def _goal_result(self, future):
            # action_msgs GoalStatus: 4 = SUCCEEDED
            status = future.result().status
            ok = status == 4
            self.seq.goal_finished(ok, f"Nav2 status {status}")
            if not ok:
                self.get_logger().error(f"mission failed: Nav2 status {status}")


def main():
    rclpy.init()
    rclpy.spin(MissionNode())
    rclpy.shutdown()
