"""Launch safety + motor bridge. Nav2/SLAM added at roadmap step 3-4."""
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        Node(package="aurora_robot", executable="safety_node",
             name="safety_node"),
        Node(package="aurora_robot", executable="motor_bridge",
             name="motor_bridge"),
    ])
