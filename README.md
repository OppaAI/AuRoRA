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
`sensors_node`, `speech_node`, `pantilt_node`, `bench` — all
`ros2 run base <name>`.

## Teleop (PS3)

```bash
sudo apt install ros-jazzy-joy ros-jazzy-teleop-twist-joy
ros2 launch base base.launch.py      # safety + motors, terminal 1
ros2 launch base teleop.launch.py    # PS3, terminal 2
```

Hold L2 (deadman) + left stick drives, L1 turbo, release stops.
Teleop publishes `cmd_vel_raw`, safety still vetoes. Verify indices
first: `ros2 topic echo /joy`. Right stick pans/tilts the camera,
R3 centres it (indices unverified, parameters on `pantilt_node`).
D-pad/photo/LED buttons from ERIC are not ported yet.

## Speech + pan-tilt look-around

Both start with `base.launch.py` (`speech:=false` / `pantilt:=false`
to opt out).

Speech: publish text, robot says it. Fish Audio API when a key is
set, Piper offline fallback (alarm phrases must work with no
network), log-only if neither is available.

```bash
export FISH_API_KEY=...        # secret: env only, never commit
export FISH_MODEL=s3-pro       # optional
export FISH_VOICE_ID=...       # optional Fish voice model id
export PIPER_BIN=piper         # optional, default piper
export PIPER_MODEL=~/voices/en.onnx
export AUDIO_PLAYER=aplay      # or paplay
ros2 topic pub --once /say std_msgs/msg/String "{data: 'Here you are, master'}"
```

Pan-tilt: ERIC servo format `{"T":133,"X":pan,"Y":tilt,"SPD":50,
"ACC":10}`, degrees from centre, clamped +-90. `pantilt_node` never
opens the UART: it publishes `esp32_cmd`, `motor_bridge` (sole
`/dev/ttyTHS1` owner) forwards servo commands only — motor commands
cannot bypass safety through that topic.

```bash
ros2 topic pub --once /look_around std_msgs/msg/Bool "{data: true}"
ros2 topic pub --once /pantilt_cmd geometry_msgs/msg/Vector3 "{x: -60.0, y: 0.0}"
ros2 topic echo /pantilt_state   # current pan/tilt, label reasoner frames
```

Sweep: centre -> left -> centre -> right -> centre, 1.5 s dwell
(parameters `sweep_pan_deg`, `sweep_tilt_deg`, `sweep_dwell_s`).

Hardware-unverified: servo direction/ranges on this unit, PS3 right
stick + R3 indices/signs, speaker device + `AUDIO_PLAYER`, Piper
binary/model paths, Fish key/voice. Code + unit tests only so far.

## Status

Steps 1-6 code done, hardware verify pending. See `docs/ROADMAP.md`.
