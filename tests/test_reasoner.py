from aurora_robot.reasoner_core import validate_suggestion
def test_valid_go():
    assert validate_suggestion('{"action":"go","place":"kitchen","reason":"clear"}',{"kitchen"})["action"]=="go"
def test_velocity_rejected():
    assert validate_suggestion({"action":"go","place":"kitchen","cmd_vel":1},{"kitchen"})["action"]=="wait"
def test_unknown_place():
    assert validate_suggestion({"action":"go","place":"mars"},{"kitchen"})["action"]=="wait"
