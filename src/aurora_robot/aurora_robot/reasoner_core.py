"""Cosmos3-Edge reasoner suggestion validation. Pure, tested.
Output goal suggestion only. Velocity fields are rejected outright."""
import json
ACTIONS={"go","wait","ask_human","return_dock"}
def build_prompt(context):
    return ("You are a home robot scene reasoner. Reply JSON only: "
      '{"action":"go|wait|ask_human|return_dock","place":str|null,'
      '"reason":str}. Never output velocity. Context: ' + json.dumps(context))
def validate_suggestion(data, places):
    if isinstance(data,str):
        try: data=json.loads(data)
        except ValueError: return {"action":"wait","place":None,"reason":"unparseable reasoner output"}
    if not isinstance(data,dict) or any(k in data for k in ("velocity","cmd_vel","linear_x","angular_z")):
        return {"action":"wait","place":None,"reason":"rejected: velocity or bad shape"}
    action=data.get("action")
    if action not in ACTIONS:
        return {"action":"wait","place":None,"reason":"unknown action"}
    place=data.get("place")
    if action=="go" and place not in places:
        return {"action":"wait","place":None,"reason":f"unknown place {place}"}
    return {"action":action,"place":place if action=="go" else None,
            "reason":str(data.get("reason",""))[:200]}
