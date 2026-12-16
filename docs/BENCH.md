# Bench bring-up (step 1)

Code done, hardware verify pending — nobody has run this on the robot yet.

```bash
python -m aurora_robot.bench            # sim, prints commands only
python -m aurora_robot.bench --live     # checklist + YES gate, drives tracks
```

Wheels off ground first. E-stop is sent before any motion and after
every step. Record: track direction correct, odom T=1001 field names,
track width, UART byte-delay still needed. Update `docs/HARDWARE.md`
with measured values.
