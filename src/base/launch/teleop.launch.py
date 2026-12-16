"""PS3 teleop, opt-in: joy + teleop_twist_joy -> cmd_vel_raw.

Output goes through safety_node like Nav2 does; teleop never
touches motors directly. Run alongside base.launch.py.
When Nav2 joins, put twist_mux in front of safety (teleop priority)
instead of both publishing cmd_vel_raw.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory("base")
    teleop = os.path.join(share, "config", "teleop.yaml")
    return LaunchDescription([
        Node(package="joy", executable="joy_node", name="joy_node"),
        Node(package="teleop_twist_joy",
             executable="teleop_node",
             name="teleop_twist_joy_node",
             parameters=[teleop],
             remappings=[("cmd_vel", "cmd_vel_raw")]),
    ])
