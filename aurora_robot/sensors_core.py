"""Sensor freshness + nearest-obstacle core. Pure, tested."""
import math, time
from dataclasses import dataclass, field

@dataclass
class SensorState:
    nearest_m: float | None = None
    stamp: float = 0.0
    detections: list = field(default_factory=list)
    def update_scan(self, ranges, angle_min=0.0, angle_inc=0.0, now=None):
        vals=[r for r in ranges if r and math.isfinite(r) and r>0.05]
        self.nearest_m=min(vals) if vals else None
        self.stamp=time.time() if now is None else now
    def age(self, now=None): return (time.time() if now is None else now)-self.stamp
    def fresh(self, max_age=0.5, now=None): return self.nearest_m is not None and self.age(now)<=max_age

def person_or_cat(detections, labels=("person","cat"), min_conf=0.5):
    return [d for d in detections if d.get("label") in labels and d.get("confidence",0)>=min_conf]
