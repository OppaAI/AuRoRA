"""Pan-tilt clamp, sweep, ERIC servo encoding. Pure, unit-tested.

ERIC motors.py: {"T":133,"X":pan,"Y":tilt,"SPD":50,"ACC":10},
pan/tilt degrees from centre, clamped +-90, centre (0,0),
left decreases pan, up increases tilt.
"""
import json

PAN_LIMIT = 90
TILT_LIMIT = 90
CENTRE = (0, 0)


def clamp_pantilt(pan, tilt):
    pan = max(-PAN_LIMIT, min(PAN_LIMIT, int(round(pan))))
    tilt = max(-TILT_LIMIT, min(TILT_LIMIT, int(round(tilt))))
    return pan, tilt


def pantilt_command(pan, tilt, speed=50):
    pan, tilt = clamp_pantilt(pan, tilt)
    return (json.dumps({"T": 133, "X": pan, "Y": tilt,
                        "SPD": int(speed), "ACC": 10}) + "\n").encode()


def sweep_sequence(pan_deg=60, tilt_deg=0, dwell_s=1.5):
    """centre -> left -> centre -> right -> centre, dwell each stop.

    Left is negative pan (ERIC). Returns [(pan, tilt, dwell_s), ...]
    so a reasoner frame at each stop can be labelled by direction.
    """
    pan_deg, tilt_deg = clamp_pantilt(abs(pan_deg), tilt_deg)
    stops = [(0, tilt_deg), (-pan_deg, tilt_deg), (0, tilt_deg),
             (pan_deg, tilt_deg), (0, tilt_deg)]
    return [(p, t, float(dwell_s)) for p, t in stops]


def joy_step(pan, tilt, axis_x, axis_y, step=5, deadzone=0.2):
    """Right-stick deflection -> accumulated position (ERIC style).

    Stick right = pan right (+), stick up (axis_y>0 in joy) = tilt up.
    TODO verify axis signs/indices on Jetson with ros2 topic echo /joy.
    """
    if abs(axis_x) > deadzone:
        pan += step if axis_x > 0 else -step
    if abs(axis_y) > deadzone:
        tilt += step if axis_y > 0 else -step
    return clamp_pantilt(pan, tilt)
