"""Launch safety + motor bridge + sensors, speech, pan-tilt,
reasoner, find-master mission, ASR.

speech:=false / pantilt:=false / reasoner:=false /
find_master:=false / asr:=false / webui:=false / narrate:=false /
display:=false / camera:=false / oak:=false / lidar:=false /
embedl:=false to opt out.
slam:=true / nav2:=true start SLAM Toolbox / Nav2 bringup (default
false until ros-jazzy-slam-toolbox + ros-jazzy-nav2-bringup are
installed).

Notes:
- lidar:=true starts lidar_node, the own D500 (STL-19P/LD19
  protocol) serial driver publishing /scan. Graceful if the
  port is absent/wrong: logs, publishes /lidar/status not-ready,
  retries. Port/baud in config/lidar.yaml — see README LiDAR.
- oak:=true starts oak_node (DepthAI v3 color+depth+cliff).
  Graceful if the OAK-D/depthai is absent: logs, retries, robot
  runs without it. Boot needs a USB 3 link (SUPER) + udev rules
  for 03e7:2485 and 03e7:f63b — see README OAK-D section.
- embedl:=true (default) autostarts Embedl Cosmos3-Edge if
  its socket is not live: detached `embedl serve ... -d`,
  launch never waits on model load, missing binary only
  warns. embedl:=false = manual start. See README Embedl.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare
from launch_ros.actions import Node


def generate_launch_description():
    share = get_package_share_directory("base")
    sensors = os.path.join(share, "config", "sensors.yaml")
    display = os.path.join(share, "config", "display.yaml")
    camera = os.path.join(share, "config", "camera.yaml")
    oak = os.path.join(share, "config", "oak.yaml")
    lidar = os.path.join(share, "config", "lidar.yaml")
    motor = os.path.join(share, "config", "motor.yaml")
    slam = os.path.join(share, "config", "slam_params.yaml")
    nav2 = os.path.join(share, "config", "nav2_params.yaml")
    return LaunchDescription([
        DeclareLaunchArgument("speech", default_value="true"),
        DeclareLaunchArgument("pantilt", default_value="true"),
        DeclareLaunchArgument("reasoner", default_value="true"),
        DeclareLaunchArgument("find_master", default_value="true"),
        DeclareLaunchArgument("asr", default_value="true"),
        DeclareLaunchArgument("webui", default_value="true"),
        DeclareLaunchArgument("narrate", default_value="true"),
        DeclareLaunchArgument("display", default_value="true"),
        DeclareLaunchArgument("camera", default_value="true"),
        DeclareLaunchArgument("oak", default_value="true"),
        DeclareLaunchArgument("lidar", default_value="true"),
        DeclareLaunchArgument("slam", default_value="false"),
        DeclareLaunchArgument("nav2", default_value="false"),
        DeclareLaunchArgument("embedl", default_value="true"),
        Node(package="base", executable="embedl_autostart",
             name="embedl_autostart",
             condition=IfCondition(LaunchConfiguration("embedl"))),
        Node(package="base", executable="safety_node",
             name="safety_node"),
        Node(package="base", executable="motor_bridge",
             name="motor_bridge", parameters=[motor]),
        Node(package="tf2_ros", executable="static_transform_publisher",
             name="base_to_lidar", arguments=[
                 "0", "0", "0", "0", "0", "0", "base_link", "lidar_link"]),
        Node(package="tf2_ros", executable="static_transform_publisher",
             name="base_to_oak", arguments=[
                 "0", "0", "0", "0", "0", "0", "base_link", "oak_link"]),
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
        Node(package="base", executable="narrate_node",
             name="narrate_node",
             condition=IfCondition(LaunchConfiguration("narrate"))),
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
        Node(package="base", executable="lidar_node",
             name="lidar_node", parameters=[lidar],
             condition=IfCondition(LaunchConfiguration("lidar"))),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("slam_toolbox"), "launch",
                    "online_async_launch.py"])]),
            launch_arguments={
                "slam_params_file": slam,
                "use_sim_time": "false",
            }.items(),
            condition=IfCondition(LaunchConfiguration("slam"))),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("nav2_bringup"), "launch",
                    "navigation_launch.py"])]),
            launch_arguments={
                "params_file": nav2,
                "use_sim_time": "false",
            }.items(),
            condition=IfCondition(LaunchConfiguration("nav2"))),
    ])
