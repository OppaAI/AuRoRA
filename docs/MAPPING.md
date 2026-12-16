# Mapping home (step 3)
Code/config done, hardware verify pending.
1. Sensors live, TF map->odom->base_link->lidar_link checked in rviz.
2. `bash scripts/map_home.sh`, drive slow, loop closure each room.
3. Save `maps/home.yaml/.pgm`, restart, localize mode, verify pose.
Named places in src/aurora_robot/missions/home.yaml get real coordinates after mapping.
