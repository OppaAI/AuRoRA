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
