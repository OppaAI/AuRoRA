"""Launch safety + motor bridge + sensors, speech, pan-tilt,
reasoner, find-master mission, ASR.

speech:=false / pantilt:=false / reasoner:=false /
find_master:=false / asr:=false / webui:=false /
display:=false / camera:=false / oak:=false / lidar:=false to opt out.
Nav2/SLAM roadmap step 3-4.

Notes:
- lidar:=true starts the LDROBOT D500 driver (ldlidar bringup)
  and auto-configures/activates its lifecycle node. Requires
  ~/nav2_deps/install/setup.bash sourced before this launch
  (nav2_util / bond / diagnostic_updater stubs) — see
  src/ldrobot-lidar-ros2 for the driver sources.
- oak:=true starts oak_node (DepthAI v3 color+depth+cliff).
  Graceful if the OAK-D/depthai is absent: logs, retries, robot
  runs without it. Boot needs a USB 3 link (SUPER) + udev rules
  for 03e7:2485 and 03e7:f63b — see README OAK-D section.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, ExecuteProcess,
                            IncludeLaunchDescription, TimerAction)
from launch.launch_description_sources import (
    PythonLaunchDescriptionSource)
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory("base")
    sensors = os.path.join(share, "config", "sensors.yaml")
    display = os.path.join(share, "config", "display.yaml")
    camera = os.path.join(share, "config", "camera.yaml")
    oak = os.path.join(share, "config", "oak.yaml")
    return LaunchDescription([
        DeclareLaunchArgument("speech", default_value="true"),
        DeclareLaunchArgument("pantilt", default_value="true"),
        DeclareLaunchArgument("reasoner", default_value="true"),
        DeclareLaunchArgument("find_master", default_value="true"),
        DeclareLaunchArgument("asr", default_value="true"),
        DeclareLaunchArgument("webui", default_value="true"),
        DeclareLaunchArgument("display", default_value="true"),
        DeclareLaunchArgument("camera", default_value="true"),
        DeclareLaunchArgument("oak", default_value="true"),
        DeclareLaunchArgument("lidar", default_value="true"),
        Node(package="base", executable="safety_node",
             name="safety_node"),
        Node(package="base", executable="motor_bridge",
             name="motor_bridge"),
        Node(package="base", executable="sensors_node",
             name="sensors_node", parameters=[sensors]),
        Node(package="base", executable="speech_node",
             name="speech_node",
             condition=IfCondition(LaunchConfiguration("speech"))),
        Node(package="base", executable="pantilt_node",
             name="pantilt_node",
             condition=IfCondition(LaunchConfiguration("pantilt"))),
        Node(package="base", executable="reasoner_node",
             name="reasoner_node",
             condition=IfCondition(LaunchConfiguration("reasoner"))),
        Node(package="base", executable="find_master_node",
             name="find_master_node",
             condition=IfCondition(LaunchConfiguration("find_master"))),
        Node(package="base", executable="asr_node",
             name="asr_node",
             condition=IfCondition(LaunchConfiguration("asr"))),
        Node(package="base", executable="webui_node",
             name="webui_node",
             condition=IfCondition(LaunchConfiguration("webui"))),
        Node(package="base", executable="display_node",
             name="display_node", parameters=[display],
             condition=IfCondition(LaunchConfiguration("display"))),
        Node(package="base", executable="camera_node",
             name="camera_node", parameters=[camera],
             condition=IfCondition(LaunchConfiguration("camera"))),
        Node(package="base", executable="oak_node",
             name="oak_node", parameters=[oak],
             condition=IfCondition(LaunchConfiguration("oak"))),
        # D500 lidar: bringup launch + lifecycle configure/activate.
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(
                    get_package_share_directory("ldlidar_node"),
                    "launch", "ldlidar_bringup.launch.py")),
            condition=IfCondition(LaunchConfiguration("lidar"))),
        TimerAction(
            period=12.0,
            condition=IfCondition(LaunchConfiguration("lidar")),
            actions=[
                ExecuteProcess(
                    cmd=["ros2", "lifecycle", "set", "/ldlidar_node",
                         "configure"],
                    output="log"),
                TimerAction(
                    period=4.0,
                    actions=[ExecuteProcess(
                        cmd=["ros2", "lifecycle", "set", "/ldlidar_node",
                             "activate"],
                        output="log")]),
            ]),
    ])
