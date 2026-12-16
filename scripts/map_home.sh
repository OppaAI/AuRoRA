#!/bin/bash
# Map home: drive slowly, then save. Hardware verify pending.
set -e
ros2 launch slam_toolbox online_async_launch.py slam_params_file:=$(ros2 pkg prefix base)/share/base/config/slam_params.yaml &
echo "Drive robot slowly around home. Ctrl-C when done, then:"
echo "ros2 run nav2_map_server map_saver_cli -f maps/home"
