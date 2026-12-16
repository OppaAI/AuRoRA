"""Launch safety + motor bridge. Nav2/SLAM added at roadmap step 3-4."""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory("base")
    sensors = os.path.join(share, "config", "sensors.yaml")
    return LaunchDescription([
        Node(package="base", executable="safety_node",
             name="safety_node"),
        Node(package="base", executable="motor_bridge",
             name="motor_bridge"),
        Node(package="base", executable="sensors_node",
             name="sensors_node", parameters=[sensors]),
    ])
