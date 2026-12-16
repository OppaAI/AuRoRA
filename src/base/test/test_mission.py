from base.mission_core import plan_steps, yaw_to_quat
def test_plan():
    m={"places":{"dock":{"x":0,"y":0}},"steps":[{"go":"dock"},{"wait":5}]}
    s=plan_steps(m); assert s[0]["place"]=="dock" and s[1]["seconds"]==5
def test_unknown_place():
    try: plan_steps({"places":{},"steps":[{"go":"mars"}]}); assert False
    except ValueError: pass
from base.mission_core import MissionSequencer
def test_sequencer_waits_for_goal_result():
    s = MissionSequencer([{"type":"goal","place":"a","x":1,"y":0,"yaw":0},
                          {"type":"wait","seconds":5},
                          {"type":"goal","place":"b","x":2,"y":0,"yaw":0}])
    assert s.poll(0)["place"] == "a"
    assert s.poll(100) is None          # goal still running, no advance
    s.goal_finished(True)
    assert s.poll(100)["type"] == "wait"
    assert s.poll(104) is None          # wait not elapsed
    assert s.poll(105)["place"] == "b"
    s.goal_finished(True)
    assert s.poll(106)["type"] == "done"
def test_sequencer_failure_stops():
    s = MissionSequencer([{"type":"goal","place":"a","x":1,"y":0,"yaw":0}])
    s.poll(0); s.goal_finished(False, "blocked")
    assert s.done and s.poll(10) is None
