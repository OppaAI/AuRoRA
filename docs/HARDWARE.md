# Hardware (from ERIC)

Reference: https://github.com/OppaAI/eric — verify on the bench
before first drive; items marked TODO were not re-verified here.

| Part | Detail |
|---|---|
| Compute | Jetson Orin Nano Super 8GB |
| Chassis | Waveshare UGV Beast, tracked, ESP32 controller |
| Motor link | Serial UART `/dev/ttyTHS1`, 115200 baud |
| Motor command | JSON `{"T":1,"L":<m/s>,"R":<m/s>}` left/right track speed |
| Odometry feedback | UART packets `T=1001` wheel speed |
| IMU feedback | UART packets `T=1003` (TODO verify) |
| LiDAR | D500, 360 degree |
| Depth | OAK-D Lite, stereo depth + YOLO on Myriad X VPU |
| Camera | Pan-tilt camera 640x480, plus webcam for confirmation |
| Speeds (ERIC) | slow 0.22, normal 0.30, fast 0.50 m/s |
| Safety (ERIC) | hard stop < 0.30 m, slow < 0.60 m |

Notes from ERIC:
- One process owns the UART port; route packets by T-type.
- Byte-by-byte write with 1 ms delay worked around JetPack UART
  buffer corruption on ttyTHS1. TODO verify still needed.
- Emergency stop: zero both tracks, `{"T":1,"L":0,"R":0}`.
