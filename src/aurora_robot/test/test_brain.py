from aurora_robot.brain_interface import validate_goal, make_status
def test_goal():
    g,_=validate_goal({"action":"go","place":"kitchen"},{"kitchen"}); assert g["place"]=="kitchen"
    g,e=validate_goal({"action":"go","place":"kitchen","cmd_vel":1},{"kitchen"}); assert g is None
def test_status():
    assert make_status("blocked",detail="cat")["status"]=="blocked"
