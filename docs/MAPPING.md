# Mapping home (step 3)

Odometry/TF are implemented; SLAM/Nav2 packages and a hardware map
run are still pending.

1. `motor_bridge` reads ESP32 T=1001 wheel feedback on `/dev/ttyTHS1`
   and publishes `/odom` plus `odom -> base_link` TF.
2. Static TFs publish `base_link -> lidar_link` and
   `base_link -> oak_link`.
3. Install the mapping stack (requires sudo):

   ```bash
   sudo apt install -y ros-jazzy-slam-toolbox ros-jazzy-nav2-bringup
   ```

4. Check frames:

   ```bash
   ros2 topic echo /odom --once
   ros2 run tf2_tools view_frames
   ```

5. Start mapping with the robot stack:

   ```bash
   ros2 launch base base.launch.py slam:=true
   ```

6. Drive slowly around the home, allow loop closures, then save:

   ```bash
   ros2 run nav2_map_server map_saver_cli -f maps/home
   ```

Named places in `src/base/missions/home.yaml` get real coordinates
after the first successful map.
