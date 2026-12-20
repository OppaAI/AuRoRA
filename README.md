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
export ROS_DOMAIN_ID=<your-domain-id>      # AuRoRA domain; topic checks need it too
ros2 launch base base.launch.py
ros2 run base bench          # sim; --live drives tracks
```

Every terminal that talks to the robot (launch, `ros2 topic ...`,
hwtest, teleop) must use the same `ROS_DOMAIN_ID`; the default
domain 0 sees no AuRoRA topics.

Package lives in `src/base/` (ament_python). Nodes:
`safety_node`, `motor_bridge`, `mission_node`, `reasoner_node`,
`sensors_node`, `speech_node`, `pantilt_node`, `bench` — all
`ros2 run base <name>`.

## Embedl reasoner (Cosmos3-Edge) autostart

`ros2 launch base base.launch.py` autostarts Embedl by default
(`embedl:=false` opts out): if the Embedl socket
`~/.embedl/run/nvidia--cosmos3-edge--orin-nano-super/embedl.sock`
is already live it does nothing; if missing and the `embedl`
binary is found (PATH, then `~/.local/bin/embedl`) it starts
`embedl serve nvidia/cosmos3-edge/orin-nano-super -d` detached —
launch does not wait for the model to load, and the reasoner
connects per request, so it picks the socket up when it appears.
Binary missing: launch warns and continues, reasoner answers
wait/describe-empty until Embedl is started manually with the
command above. `REASONER_SOCKET=<path>` overrides the socket path;
`REASONER_ENDPOINT=<url>` (legacy TCP) is used only when no socket
is set. Neither set = default socket above. WebUI `/tests` #11
(reasoner describe) needs the socket live; give autostart a
minute after launch before running it.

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

## Find master mission

"Look around the room for me, stop in front of me, sweep and
describe me and my wearing." Starts with `base.launch.py`
(`find_master:=false` / `reasoner:=false` to opt out).

```
IDLE --find_master true--> SEARCH --person--> APPROACH
SEARCH: pan-tilt sweep, rotate base ~90 deg, repeat (3 rounds),
        then say "I cannot find you, master."
APPROACH: cmd_vel_raw toward bearing (safety gate vetoes),
        stop at 1.0 m, say "Here you are, master."
        Lost person 5 s / 60 s timeout -> back to SEARCH.
DESCRIBE: sweep again, ask reasoner/VLM (task=describe) to
        describe him and his clothing, speak the reply;
        no endpoint / 35 s timeout -> fallback line, never hangs.
DONE. find_master false or find_master_cancel stops, zero velocity.
```

```bash
ros2 topic pub --once /find_master std_msgs/msg/Bool "{data: true}"
ros2 topic pub --once /find_master std_msgs/msg/Bool "{data: false}"  # cancel
ros2 topic echo /find_master_state
```

Topics: in `person_detection` (also `oakd/detections`) JSON
`{label, confidence, bearing_deg, distance_m}` or a list /
`{"detections": [...]}`; `nearest_obstacle_m` is the fallback stop
distance; `camera_frame` base64 frame + `pantilt_state` label the
VLM request; out `look_around`, `cmd_vel_raw` (only velocity —
never `cmd_vel_safe`), `say`, `reasoner_context`. Thresholds and
timeouts are `find_master_node` parameters (`stop_distance_m`,
`approach_speed`, `max_search_rounds`, `lost_person_s`,
`describe_timeout_s`, ...; defaults in `find_master_core.py`).

Autonomous is on by default once started: after `max_search_rounds`
of searching with no person, the mission enters WANDER instead of
giving up — look around, creep forward, turn, repeat — and
approaches immediately when a person reappears. WANDER never
drives forward into a cliff or a < 0.5 m obstacle (checked from
`/oak/cliff` + `nearest_obstacle_m`); the safety gate still vetoes
everything downstream. Start/stop from the WebUI `/drive`
Autonomous card (`/api/autonomous`) or by hand with the
`find_master` topic above.

Hardware-unverified: Nav2/map not used by this mission (bearing
steering only, no obstacle avoidance beyond the safety gate);
reasoner endpoint (`REASONER_ENDPOINT`) unset means fallback
line. YOLO person/box decoding was verified on the OAK-D Lite
2026-12-19 (bus test image -> person 0.87 / bus 0.82, live robot
frame -> `{"detections": []}` in an empty room).

## LiDAR (D500, own driver)

`lidar_node` starts with `base.launch.py` (`lidar:=false` to opt
out). Own serial parser (`base/lidar_core.py`) for the LDROBOT
D500 kit (STL-19P sensor, LD19-family protocol): UART 230400 8N1,
47-byte packets, CRC-8. No third-party ROS driver package — the
old `ldlidar_node` submodule never landed as a gitlink and its
`.gitmodules` was removed, which broke launch; that path is gone.

- `/scan` — `sensor_msgs/LaserScan`, frame `lidar_link`, 720 bins,
  angle 0 = front, counter-clockwise positive (the lidar reports
  clockwise angles; the driver negates them), range 0.03–12 m,
  empty/no-return bins are `inf`. Feeds `safety_node` front arc,
  SLAM, and Nav2 (`scan_topic: /scan`).
- `/lidar/status` — `std_msgs/String`, `running port=... baud=...
  speed=...deg/s` or `not-ready: <reason>` (republished 1 Hz)

Params: `src/base/config/lidar.yaml` (port, baud, frame, bins,
range, `angle_offset_deg` mounting yaw, retry/stale). Missing
port, permission denied, or no packets never crashes the launch:
the node logs, publishes not-ready, retries every `retry_s`.

Port: `port: auto` (default) picks the D500 kit USB adapter
by-id entry — CP210x/Silicon Labs, or QinHeng 1a86 CH343-class
on `ttyACM` — falling back to `/dev/ttyACM0` then
`/dev/ttyUSB0`. Device numbers move when other USB serial
devices come and go; check
`ls -l /dev/ttyACM* /dev/ttyUSB* /dev/serial/by-id/` and set
`port:` to the stable by-id path to pin one. Serial permission needs the `dialout` group (see
Troubleshooting). The lidar must be spinning — it streams on its
own once powered, no start command. Verify live (launch running
in another terminal):

```bash
export ROS_DOMAIN_ID=<your-domain-id>
ros2 topic hz /scan
ros2 topic echo /lidar/status
ros2 topic echo /nearest_obstacle_m
```

Want ~10 Hz scans, `running ... speed=` near 3600 deg/s, and
nearest obstacle dropping as a wall approaches the front arc.

## OAK-D (DepthAI v3)

`oak_node` starts with `base.launch.py` (`oak:=false` to opt out).
Color + stereo depth on-device, depth aligned to color:

- `/oak/color/image_raw` — `sensor_msgs/Image` bgr8, 640x400 @ 15 fps
- `/oak/depth/image_raw` — `sensor_msgs/Image` 16UC1, mm, 640x400
- `/oak/cliff` — `std_msgs/Bool`, drop suspected from the lower-front
  depth band (median far / mostly no-return). **Publish-only:
  thresholds in `config/oak.yaml` are untuned and safety does not
  gate velocity on it yet.** Tune on the real floor/stair edge first.
- `/oak/status` — `std_msgs/String`, `booted usb=SUPER` or
  `not-ready: <reason>` (republished 1 Hz)

Params: `src/base/config/oak.yaml` (sizes, fps, retry/stale,
cliff thresholds). Missing depthai/device/boot failure never
crashes the launch: the node logs, publishes not-ready + cliff
true, retries every `retry_s`; a dropped device reconnects.

Needs: DepthAI 3.3.0 (`pip install depthai` in `~/AuRoRA/.venv`),
a USB 3 link, and udev rules for BOTH ids in
`/etc/udev/rules.d/99-luxonis.rules`:

```
SUBSYSTEM=="usb", ATTRS{idVendor}=="03e7", ATTRS{idProduct}=="2485", MODE="0666", GROUP="plugdev"
SUBSYSTEM=="usb", ATTRS{idVendor}=="03e7", ATTRS{idProduct}=="f63b", MODE="0666", GROUP="plugdev"
```

Then `sudo udevadm control --reload-rules && sudo udevadm trigger`
and replug. Idle `03e7:2485` at 480M is the normal bootloader
state; speed trains to SUPER only after firmware boot. Boot test:
`timeout 30 python3 -c "import depthai as dai; p=dai.Pipeline(); d=p.getDefaultDevice(); print(d.getDeviceInfo(), d.getUsbSpeed())"`
— want `X_LINK_BOOTED ... UsbSpeed.SUPER`, exit 0. Verify live:

```bash
export ROS_DOMAIN_ID=<your-domain-id>
ros2 topic hz /oak/color/image_raw
ros2 topic hz /oak/depth/image_raw
ros2 topic echo /oak/status
ros2 topic echo /oak/cliff
```

YOLO is live on the VPU: `oak_node` runs the yolov8n blob
(416x416 @ 5 fps) and publishes `/person_detection` as
`{"detections": [{label, confidence, bearing_deg, distance_m,
xmin..ymax}]}` (COCO labels, sorted by confidence). `distance_m`
is the median stereo depth inside the bbox centre, `bearing_deg`
comes from the color-camera intrinsics (positive = left).
`/oak/color/image_raw` carries red person / green other boxes at
640x400, which is also the WebUI video feed — that is what the
robot sees. Blob discovery: `yolo_blob` param (`config/oak.yaml`),
`$YOLO_BLOB`, then `~/AGi-dev/eric/models/yolov8n_openvino_2022.1_
4shave.blob` / `~/AuRoRA/models/...`; missing blob = color+depth
only, never a crash. `safety_node` gates forward motion on
`/oak/cliff` (cliff thresholds in `oak.yaml` are still untuned —
watch for false stops on your floor).

Why not SpatialDetectionNetwork: on-device spatial detection +
stereo @ 15 fps reproducibly crashes the OAK-D Lite (SIPP OOM /
heap corruption). The working combo is plain NeuralNetwork +
DetectionParser with `runOnHost=True`, median filter off, verified
live 2026-12-19.

## Status

Steps 1-6 code done, hardware verify pending. See `docs/ROADMAP.md`.

## ASR (SenseVoice + VAD, same stack as Aiko)

Mic -> energy VAD (Aiko thresholds, optional Silero confirm) ->
SenseVoice via sherpa-onnx -> `heard` JSON `{text, language?}` +
`heard_text` plain. Starts with `base.launch.py` (`asr:=false` to
opt out); missing model/runtime/mic logs a warning and idles,
never crashes launch. Muted while `speaking` is true, so the
robot does not hear its own TTS.

No setup / no env needed normally (model files are NOT in this
repo, and nothing is downloaded or copied): the node
auto-discovers `model.int8.onnx` with `tokens.txt` beside it —
`~/AuRoRA/models`, `~/models`, Aiko's HF cache
`~/.cache/huggingface/hub` (SenseVoice reused read-only), then
`~/Aiko-chan` — and imports sherpa-onnx from system python, else
`~/AuRoRA/.venv`, else Aiko's venv site-packages. Launch log
prints the chosen model path + sherpa source; if a piece is
missing it names the exact piece and every root searched.
Test #4 (`/tests` or hwtest) prints the same diagnosis.

Env overrides only when you want a specific model/mic:

```bash
export SENSEVOICE_MODEL=~/models/sense-voice/model.int8.onnx  # override
export SENSEVOICE_TOKENS=~/models/sense-voice/tokens.txt  # optional
export SILERO_VAD_MODEL=~/models/silero_vad.onnx          # optional
export MIC_DEVICE=plughw:1,0     # USB PnP mic (card 1); arecord -l lists
export MIC_GAIN=8                # software gain, clipped; PnP mic is
                                 # very soft even at Mic 100%, start at 8
                                 # (default 1.0; hwtest mic step uses it too)
export MIC_BACKEND=arecord       # or sounddevice (pip install sounddevice)
export ASR_LANGUAGE=auto         # auto/en/ja/zh/ko/yue
ros2 topic echo /heard_text
```

Voice commands (existing topics only): "come here" / "find me" ->
`find_master` true; "stop" -> `find_master` false (stop wins over
every other phrase); "look around" -> `look_around`; "describe
me" -> sweep + reasoner describe. A few Chinese/Japanese variants
are mapped but UNVERIFIED until hwtest step 4 passes with them.

## Hardware acceptance test (you, on the Jetson)

Not unit tests — you testing every part actually works:

```bash
colcon build --symlink-install && source install/setup.bash
ros2 launch base base.launch.py      # terminal 1
ros2 launch base teleop.launch.py    # terminal 2 (drive steps)
ros2 run base hwtest                 # terminal 3
```

12 numbered steps: 1 Piper TTS, 2 Fish TTS, 3 mic record/playback,
4 VAD+ASR, 5 pan-tilt sweep, 6 PS3 indices, 7 motors bench
(wheels off ground, YES gate), 8 teleop + deadman, 9 LiDAR wall
stop, 10 OAK-D depth/YOLO, 11 reasoner describe, 12 find-master.
Each step explains, warns, waits for Enter, runs, asks
pass/fail/skip + note. Nothing drives without per-step
confirmation; Ctrl-C sends stop and still saves
`hwtest-report-<date>.md` — paste that file back.

Hardware-unverified: mic device/gain, SenseVoice model path +
sherpa-onnx on this Jetson, Silero confirm, Chinese/Japanese
command variants, plus everything from earlier sections (servo,
PS3 indices, speaker, Piper/Fish, YOLO blob, reasoner endpoint).
Code + unit tests only until hwtest passes on hardware.

## WebUI (face + tests + drive/chat/camera)

Starts with `base.launch.py` (`webui:=false` to opt out), stdlib
HTTP only, no Gradio/CDN. Open `http://<jetson-ip>:8088`
(`WEBUI_PORT` env / `port` param to change).

**LAN only, no login in v1 — never port-forward this page.**
Anyone on the LAN can drive the robot from it.

- `/face` — full-screen robot face in the browser (MJPEG
  `/face.mjpg`, click/tap for fullscreen): same PIL renderer,
  92 expressions, blink/gaze and `audio_rms` volume lips as the
  LCD, driven by the same state topics. Works with the LCD panel
  dead/absent; `display_node` still drives the panel if it revives.
- `/tests` — one card per hwtest step (same list/actions/report as
  terminal `hwtest`): Run, live output, Pass/Fail/Skip + note,
  download `hwtest-report-<date>.md`. Bench step needs the
  wheels-off-ground confirm checkbox. One test at a time; Cancel
  sends stop + cancels find-master.
- `/drive` — camera feed (MJPEG `/camera.mjpg?src=oak|pantilt`,
  640x400 annotated OAK-D at ~5 fps, small and fast enough to see
  what the robot sees), Autonomous card: Start/Stop autonomous
  (`/api/autonomous`, drives the find-master mission incl. WANDER)
  with live status + latest YOLO detections, hold-to-drive pad +
  WASD/arrows, speed capped 0.4 m/s (teleop turbo), pan-tilt pad +
  look-around, find-master start/cancel, status (nearest obstacle,
  sensors fresh, pan/tilt, mission state, speaking), chatbot:
  text -> reasoner chat mode (`{action:"chat", reply}`, velocity
  rejected) -> reply shown and spoken via `say`; ASR `heard_text`
  appears in the chat log live.

Spoken narration (`narrate_node`, on by default, `narrate:=false`
to opt out): every `speak_distance_m` (1.0 m) of travel the robot
says what it sees — "I see person 2.2 meters to the right,
obstacle ... ahead." — via `say`. Cliff / obstacle < 0.6 m warns
immediately. Travel is integrated from `cmd_vel_safe`, so it
needs no odometry.

Safety: drive publishes `cmd_vel_raw` ONLY, safety gate vetoes;
deadman heartbeat — release button/key or browser disconnect
(>0.5 s no heartbeat) publishes zero velocity. WebUI never
publishes `cmd_vel_safe` or ESP32/motor commands.

Camera: subscribes Image + `<topic>/compressed` on params
`oak_image_topic` (default `/oak/color/image_raw`, oak_node) and
`pantilt_image_topic` (default `/pantilt/image`); JPEG via PIL
(rgb8/bgr8/mono8/rgba8/bgra8), placeholder frame when no camera.
Latest frame is published base64 on `camera_frame` at 1 Hz, so
find-master describe gets a real frame once a camera driver runs.

Hardware-unverified: camera topic names/encodings + PIL on Jetson,
MJPEG in his browser, drive feel/latency on LAN, chat with real
reasoner endpoint, test actions from web (same code as hwtest,
but unrun), plus all earlier unverified items.

## Cosmos3-Edge reasoner (Embedl Unix socket)

Embedl serve has no TCP port in the current CLI (no `--port` flag);
it serves OpenAI chat completions over a Unix socket. Verified on
the Jetson 2026-12-16: infer 54.7 tok/s, `/v1/models` lists
`cosmos3-edge`, max_model_len 4096.

```bash
embedl login --site https://embedl.com
embedl serve nvidia/cosmos3-edge/orin-nano-super -d
export REASONER_SOCKET=$HOME/.embedl/run/nvidia--cosmos3-edge--orin-nano-super/embedl.sock
curl --unix-socket "$REASONER_SOCKET" http://localhost/v1/models
# REASONER_MODEL optional, default cosmos3-edge
ros2 launch base base.launch.py
```

`REASONER_SOCKET` takes precedence over the legacy TCP
`REASONER_ENDPOINT`. Goal/describe/chat modes all go through it;
camera frames are sent as `image_url` data URIs. Missing socket or
server down: suggestions fall back to wait, never velocity.

## Troubleshooting (Jetson launch)

- `sensors_node` dies, "Cannot have a value before
  ros__parameters": `config/sensors.yaml` must be a ROS 2 params
  file (`sensors_node:` -> `ros__parameters:`). Fixed; pull and
  rebuild.
- `speech_node` dies, `RcutilsLogger.info() takes 2 positional
  arguments`: rclpy loggers take one string, no `%s` args. Fixed
  in speech/asr/motor_bridge/reasoner nodes; pull and rebuild.
- `motors unavailable ... Permission denied: '/dev/ttyTHS1'`,
  simulation mode: user not in `dialout` group.

  ```bash
  sudo usermod -aG dialout $USER
  # log out and back in (or reboot), then check:
  groups          # must list dialout
  ls -l /dev/ttyTHS1
  ```

  Alternative: a udev rule granting the group/device access.
  Until fixed the robot drives nothing (simulation mode).

## Face display (LCD)

Waveshare 1.5in SPI LCD shows a cute face by default
(`display_mode: face` in `src/base/config/display.yaml`; `status`
shows the text rows screen instead). Black panel, big white pill
eyes, tiny mouth, blush — drawn with PIL primitives only, no
assets, no status text on the face. Expressions follow robot
state: idle, excited (person seen), confused, moving, speaking,
thinking, sleepy, alert (obstacle close), error. Behind those
9 core states is an original parametric library of 92 named
expressions/animations (`base/face_expressions.py`: idle, happy,
love, sleepy, thinking, confused, alert, moving, speaking,
seasonal, icons) rotating on a deterministic schedule — idle
draws from the widest pool, alert/error interrupt immediately.

Volume lips: while speaking, mouth height follows the voice
volume. `speech_node` publishes the TTS audio RMS level (~20 Hz)
on `audio_rms`; `display_node` smooths it (fast attack, slower
release, decays when stale) and the mouth opens with loudness,
closes in silence between words. If no level arrives while
speaking, the mouth falls back to a rhythmic fake flap.
Blank panel diagnosis: `display_node` publishes `/display/status`
at 1 Hz — `ready frames=N state=...` means frames reached the
panel (black then = backlight/wiring); `not-ready ... error=...`
names the exact SPI/GPIO failure and retry countdown, also
warned in the launch log on every attempt. First successful
frame is logged as `LCD first frame pushed`.
