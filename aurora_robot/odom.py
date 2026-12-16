"""Parse ERIC ESP32 odometry feedback (T=1001). Pure, tested.

TODO verify field names on bench: ERIC docs name T=1001 odom, exact
keys unconfirmed. Parser accepts common variants, rejects junk.
"""
import json
from dataclasses import dataclass


@dataclass
class Odom:
    left_m_s: float = 0.0
    right_m_s: float = 0.0
    raw: dict | None = None


def parse_odom(line: bytes | str) -> Odom | None:
    try:
        d = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(d, dict) or d.get("T") != 1001:
        return None
    def pick(*keys):
        for k in keys:
            if isinstance(d.get(k), (int, float)):
                return float(d[k])
        return 0.0
    return Odom(pick("L", "left", "vl"), pick("R", "right", "vr"), d)
