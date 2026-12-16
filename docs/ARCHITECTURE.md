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
