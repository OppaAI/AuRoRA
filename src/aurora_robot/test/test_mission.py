from aurora_robot.mission_core import plan_steps, yaw_to_quat
def test_plan():
    m={"places":{"dock":{"x":0,"y":0}},"steps":[{"go":"dock"},{"wait":5}]}
    s=plan_steps(m); assert s[0]["place"]=="dock" and s[1]["seconds"]==5
def test_unknown_place():
    try: plan_steps({"places":{},"steps":[{"go":"mars"}]}); assert False
    except ValueError: pass
