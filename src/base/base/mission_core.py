"""Mission YAML -> ordered goals. Pure, tested."""
import math
def plan_steps(mission):
    places=mission.get("places") or {}
    out=[]
    for step in mission.get("steps") or []:
        if "go" in step:
            name=step["go"]
            if name not in places: raise ValueError(f"unknown place {name}")
            p=places[name]
            out.append({"type":"goal","place":name,"x":float(p["x"]),"y":float(p["y"]),
                        "yaw":float(p.get("yaw",0.0))})
        elif "wait" in step:
            out.append({"type":"wait","seconds":float(step["wait"])})
        else: raise ValueError(f"unknown step {step}")
    return out
def yaw_to_quat(yaw): return (0.0,0.0,math.sin(yaw/2),math.cos(yaw/2))

class MissionSequencer:
    """One step at a time: a goal step finishes only on Nav2 result,
    a wait step only after its seconds elapse. Pure, tested.
    States: idle -> running_goal/waiting -> idle ... -> done/failed.
    """
    def __init__(self, steps):
        self.steps = list(steps); self.i = 0
        self.state = "idle"; self.wait_until = None; self.fail_reason = None
    @property
    def done(self): return self.state in ("done", "failed")
    def poll(self, now):
        """Return next action dict or None. now = monotonic seconds."""
        if self.done: return None
        if self.state == "running_goal": return None
        if self.state == "waiting":
            if now < self.wait_until: return None
            self.state = "idle"; self.i += 1
        if self.i >= len(self.steps):
            self.state = "done"; return {"type": "done"}
        step = self.steps[self.i]
        if step["type"] == "wait":
            self.state = "waiting"; self.wait_until = now + step["seconds"]
            return {"type": "wait", "seconds": step["seconds"]}
        self.state = "running_goal"
        return dict(step)
    def goal_finished(self, succeeded, reason=""):
        if self.state != "running_goal": return
        if succeeded:
            self.state = "idle"; self.i += 1
        else:
            self.state = "failed"; self.fail_reason = reason or "goal failed"
