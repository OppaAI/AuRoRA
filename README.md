# AuRoRA

Simple autonomous home robot first. Brain later.

AuRoRA is the robot body + navigation for Grace. The AuRoRA brain
(currently in the AGi repo) moves into this repo later, behind a clean
mission/goal interface. Until then: drive around a home safely.

Successor to [ERIC](https://github.com/OppaAI/eric) — same hardware,
this time with ROS 2 instead of a hand-rolled loop.

## Stack

- Jetson Orin Nano Super 8GB, Ubuntu, ROS 2 Jazzy
- Nav2 + SLAM Toolbox, D500 LiDAR, OAK-D Lite depth + on-VPU YOLO
- Waveshare UGV Beast, ESP32 motor controller over UART
- Cosmos3-Edge reasoner (Embedl build, 88 tok/s measured on Orin Nano):
  scene understanding and goal suggestion only — never direct motors

## Safety first

1. LiDAR/depth safety node overrides every velocity command.
2. Hard stop under 0.30 m, slow under 0.60 m (ERIC thresholds).
3. Reasoner/brain suggests goals; Nav2 drives; safety vetoes.
4. No motion without a fresh sensor reading.

## Milestone 1

Drive to a named room, avoid furniture, stop for a person or cat,
return to dock.

## Build (ROS 2 Jazzy)

```bash
colcon build --symlink-install
source install/setup.bash
ros2 launch base base.launch.py
ros2 run base bench          # sim; --live drives tracks
```

Package lives in `src/base/` (ament_python). Nodes:
`safety_node`, `motor_bridge`, `mission_node`, `reasoner_node`,
`sensors_node`, `bench` — all `ros2 run base <name>`.

## Teleop (PS3)

```bash
sudo apt install ros-jazzy-joy ros-jazzy-teleop-twist-joy
ros2 launch base base.launch.py      # safety + motors, terminal 1
ros2 launch base teleop.launch.py    # PS3, terminal 2
```

Hold L2 (deadman) + left stick drives, L1 turbo, release stops.
Teleop publishes `cmd_vel_raw`, safety still vetoes. Verify indices
first: `ros2 topic echo /joy`. Pan-tilt/D-pad/photo/LED buttons from
ERIC are not ported yet.

## Status

Steps 1-6 code done, hardware verify pending. See `docs/ROADMAP.md`.
