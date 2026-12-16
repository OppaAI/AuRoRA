"""AuRoRA brain interface: mission/goal/status JSON schema.
Brain (AGi today, this repo later) sends goals; body reports status.
Brain never sends velocity. Safety node only motor path."""
import json
GOAL_ACTIONS={"go","wait","ask_human","return_dock","stop"}
STATUSES={"idle","navigating","waiting","blocked","done","error","estop"}
def validate_goal(data, places):
    if isinstance(data,str):
        try: data=json.loads(data)
        except ValueError: return None,"unparseable"
    if not isinstance(data,dict): return None,"not object"
    if any(k in data for k in ("velocity","cmd_vel","linear_x","angular_z")):
        return None,"velocity forbidden"
    if data.get("action") not in GOAL_ACTIONS: return None,"bad action"
    if data["action"]=="go" and data.get("place") not in places:
        return None,"unknown place"
    return {"action":data["action"],"place":data.get("place"),
            "reason":str(data.get("reason",""))[:200]},"ok"
def make_status(status, place=None, detail=""):
    if status not in STATUSES: raise ValueError(status)
    return {"status":status,"place":place,"detail":str(detail)[:200]}
class BrainAdapter:
    """Stub: AGi AuRoRA brain plugs in here later."""
    def __init__(self, places): self.places=places
    def goal_from_brain(self, payload): return validate_goal(payload,self.places)
