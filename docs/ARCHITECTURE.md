# Architecture

```text
mission YAML / AuRoRA brain (later)
        |  goal (named place / pose)
        v
  mission_node ----> Nav2 (plan + control) ----> cmd_vel_raw
                                                      |
  Cosmos3-Edge reasoner -- goal suggestion only       v
                                                safety_node
                                          LiDAR + depth veto/slow
                                                      |
                                                      v
                                                cmd_vel_safe
                                                      |
                                                motor_bridge
                                          diff-drive -> track speeds
                                          UART JSON to ESP32 (ERIC)
```

Rules:
- Safety node is the only path to motors. Nothing bypasses it.
- Reasoner and brain never publish velocity. Goals only.
- Stale sensors = stop. No reading, no motion.
- SLAM Toolbox owns the map; Nav2 owns path and recovery.
- Brain interface: mission in, status out. Internal modules can
  change without touching Nav2 or safety.

Live data paths (implemented 2026-12-19):
- oak_node: color+depth+cliff, on-VPU yolov8n (host DetectionParser)
  -> /person_detection (label/confidence/bearing/distance/box).
- find_master_node: /person_detection -> SEARCH/WANDER/APPROACH/
  DESCRIBE -> cmd_vel_raw (WebUI /api/autonomous starts/stops it).
- safety_node: /scan + /oak/cliff -> cmd_vel_safe (cliff blocks
  forward, allows turn/reverse).
- narrate_node: /person_detection + /cmd_vel_safe travel ->
  /say every 1 m ("I see person ..."), hazards warn immediately.
- motor_bridge: sole /dev/ttyTHS1 owner; reads ESP32 T=1001 wheel
  feedback -> /odom + odom->base_link TF. Static TFs publish
  base_link->lidar_link and base_link->oak_link. SLAM/Nav2 consume
  /odom + /scan + TF when slam:=true / nav2:=true; defaults stay
  off until ros-jazzy-slam-toolbox and ros-jazzy-nav2-bringup are
  installed (sudo).
