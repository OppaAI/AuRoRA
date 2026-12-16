"""Diff-drive to track speeds, ERIC UART JSON. Pure, unit-tested."""
import json

MAX_SPEED = 0.50  # m/s, ERIC fast


def track_speeds(linear_x: float, angular_z: float,
                 track_width_m: float = 0.30) -> tuple[float, float]:
    """TODO verify track width on hardware."""
    half = angular_z * track_width_m / 2.0
    left = max(-MAX_SPEED, min(MAX_SPEED, linear_x - half))
    right = max(-MAX_SPEED, min(MAX_SPEED, linear_x + half))
    return left, right


def motor_command(left: float, right: float) -> bytes:
    """ERIC protocol: {"T":1,"L":speed,"R":speed} newline framed."""
    return (json.dumps({"T": 1, "L": round(left, 3),
                         "R": round(right, 3)}) + "\n").encode()


STOP_COMMAND = motor_command(0.0, 0.0)


# ESP32 commands other nodes may ask motor_bridge (sole UART owner) to
# forward. Servo only: T=1 motors must go through safety, never here.
FORWARDABLE_T = {133}


def forwardable_esp32_cmd(text):
    """Validate an esp32_cmd JSON string. Returns bytes or None."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or data.get("T") not in FORWARDABLE_T:
        return None
    return (json.dumps(data) + "\n").encode()
