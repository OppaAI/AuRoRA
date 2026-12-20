import json

from base.find_master_core import (ARRIVED_LINE, DESCRIBE_FALLBACK,
                                   GIVE_UP_LINE, FindMaster,
                                   FindMasterParams,
                                   description_from_reply,
                                   parse_person_detection)
from base.reasoner_core import validate_description
from base.reasoner_node import Reasoner


def machine(**kw):
    return FindMaster(FindMasterParams(**kw))


def person(bearing=0.0, distance=3.0, conf=0.9):
    return {"label": "person", "confidence": conf,
            "bearing_deg": bearing, "distance_m": distance}


def types(actions):
    return [a["type"] for a in actions]


def test_parse_detection_formats():
    assert parse_person_detection(json.dumps(person()))["label"] == "person"
    assert parse_person_detection([person(conf=0.6),
                                   person(conf=0.95)])["confidence"] == 0.95
    assert parse_person_detection(
        {"detections": [person()]}) is not None
    assert parse_person_detection({"label": "cat",
                                   "confidence": 0.99}) is None
    assert parse_person_detection(person(conf=0.2)) is None
    assert parse_person_detection("not json") is None


def test_search_sweeps_then_approach_on_person():
    m = machine()
    acts = m.start(0.0)
    assert m.state == "SEARCH" and "look_around" in types(acts)
    m.on_detection(person(bearing=30.0), 1.0)
    assert m.state == "APPROACH"
    vel = [a for a in m.tick(1.1) if a["type"] == "velocity"][0]
    assert vel["linear_x"] == 0.0        # turn to face first
    assert vel["angular_z"] > 0          # bearing right -> turn right


def test_approach_drives_and_stops_at_one_metre():
    m = machine()
    m.start(0.0)
    m.on_detection(person(bearing=0.0, distance=3.0), 0.5)
    vel = [a for a in m.tick(0.6) if a["type"] == "velocity"][0]
    assert vel["linear_x"] == m.p.approach_speed
    m.on_detection(person(bearing=0.0, distance=0.9), 2.0)
    acts = m.tick(2.1)
    assert m.state == "DESCRIBE"
    says = [a["text"] for a in acts if a["type"] == "say"]
    assert says == [ARRIVED_LINE]
    assert "look_around" in types(acts)          # sweep before describe
    stop = [a for a in acts if a["type"] == "velocity"][0]
    assert stop["linear_x"] == 0.0 and stop["angular_z"] == 0.0


def test_stop_distance_falls_back_to_nearest_obstacle():
    m = machine()
    m.start(0.0)
    m.on_nearest(0.8)
    det = person(distance=None)
    m.on_detection(det, 0.5)
    m.tick(0.6)
    assert m.state == "DESCRIBE"


def test_lost_person_returns_to_search():
    m = machine(lost_person_s=5.0)
    m.start(0.0)
    m.on_detection(person(), 1.0)
    acts = m.tick(7.0)
    assert m.state == "SEARCH" and "look_around" in types(acts)


def test_approach_timeout_returns_to_search():
    m = machine(approach_timeout_s=10.0, lost_person_s=100.0)
    m.start(0.0)
    m.on_detection(person(), 0.0)
    m.on_detection(person(), 9.0)     # still seen, just never arrives
    m.tick(11.0)
    assert m.state == "SEARCH"


def test_search_rotates_between_rounds_then_gives_up():
    m = machine(search_sweep_s=10.0, search_rotate_s=3.0,
                max_search_rounds=2, wander_enabled=False)
    m.start(0.0)
    acts = m.tick(10.0)               # sweep done -> rotate base
    vel = [a for a in acts if a["type"] == "velocity"][0]
    assert vel["angular_z"] == m.p.turn_speed and vel["linear_x"] == 0.0
    acts = m.tick(13.0)               # round 2 sweep
    assert m.state == "SEARCH" and "look_around" in types(acts)
    m.tick(23.0)                      # round 2 rotate
    acts = m.tick(26.0)               # give up, out loud
    assert m.state == "DONE"
    assert GIVE_UP_LINE in [a["text"] for a in acts if a["type"] == "say"]


def _arrived_machine(**kw):
    m = machine(**kw)
    m.start(0.0)
    m.on_detection(person(distance=0.9), 0.5)
    m.tick(0.6)
    assert m.state == "DESCRIBE"
    return m


def test_describe_prompt_and_spoken_reply():
    m = _arrived_machine(describe_sweep_s=8.0)
    assert m.tick(5.0) == []          # still sweeping
    acts = m.tick(9.0)
    ctx = [a["context"] for a in acts
           if a["type"] == "reasoner_context"][0]
    assert ctx["task"] == "describe"
    assert "wearing" in ctx["prompt"] and "glasses" in ctx["prompt"]
    reply = json.dumps({"action": "describe",
                        "description": "You are wearing a blue shirt, "
                                       "master."})
    acts = m.on_reasoner_reply(reply, 12.0)
    assert m.state == "DONE"
    assert "blue shirt" in [a["text"] for a in acts
                            if a["type"] == "say"][0]


def test_describe_timeout_says_fallback():
    m = _arrived_machine(describe_sweep_s=8.0, describe_timeout_s=35.0)
    m.tick(9.0)
    acts = m.tick(45.0)
    assert m.state == "DONE"
    assert DESCRIBE_FALLBACK in [a["text"] for a in acts
                                 if a["type"] == "say"]


def test_describe_no_endpoint_reply_says_fallback():
    m = _arrived_machine(describe_sweep_s=1.0)
    m.tick(2.0)
    acts = m.on_reasoner_reply(
        {"action": "describe", "description": "",
         "reason": "reasoner endpoint not configured"}, 3.0)
    assert DESCRIBE_FALLBACK in [a["text"] for a in acts
                                 if a["type"] == "say"]


def test_wander_after_search_then_approach_on_person():
    m = machine(search_sweep_s=1.0, search_rotate_s=1.0,
                max_search_rounds=1, wander_look_s=2.0,
                wander_drive_s=2.0, wander_turn_s=1.0)
    m.start(0.0)
    m.tick(1.0)               # sweep -> rotate
    acts = m.tick(2.0)        # rounds done -> WANDER, look around
    assert m.state == "WANDER" and "look_around" in types(acts)
    assert m.tick(3.0) == []  # still looking
    acts = m.tick(4.0)        # look done -> creep forward
    vel = [a for a in acts if a["type"] == "velocity"][0]
    assert vel["linear_x"] == m.p.wander_speed
    m.on_detection(person(bearing=5.0, distance=3.0), 4.5)
    assert m.state == "APPROACH"


def test_wander_never_drives_into_a_cliff():
    m = machine(search_sweep_s=1.0, search_rotate_s=1.0,
                max_search_rounds=1, wander_look_s=1.0,
                wander_drive_s=5.0, wander_turn_s=1.0)
    m.start(0.0)
    m.tick(1.0)
    m.tick(2.0)               # WANDER look
    m.on_cliff(True)
    acts = m.tick(3.0)        # look done but cliff: turn, no forward
    vel = [a for a in acts if a["type"] == "velocity"][0]
    assert vel["linear_x"] == 0.0 and vel["angular_z"] == m.p.turn_speed
    m.on_cliff(False)
    acts = m.tick(3.5)        # still turning (escape), now clear
    vel = [a for a in acts if a["type"] == "velocity"][0]
    assert vel["linear_x"] == 0.0 and vel["angular_z"] == m.p.turn_speed


def test_approach_turns_instead_of_pushing_when_blocked():
    m = machine(wander_hazard_m=0.5)
    m.start(0.0)
    m.on_detection(person(bearing=0.0, distance=3.0), 0.5)
    m.on_nearest(0.3)
    vel = [a for a in m.tick(0.6) if a["type"] == "velocity"][0]
    assert vel["linear_x"] == 0.0 and vel["angular_z"] == m.p.turn_speed
    m.on_nearest(2.0)
    vel = [a for a in m.tick(0.7) if a["type"] == "velocity"][0]
    assert vel["linear_x"] == m.p.approach_speed


def test_cancel_stops_and_zeroes_velocity():
    m = machine()
    m.start(0.0)
    m.on_detection(person(), 0.5)
    acts = m.cancel(1.0)
    assert m.state == "IDLE"
    vel = [a for a in acts if a["type"] == "velocity"][0]
    assert vel["linear_x"] == 0.0 and vel["angular_z"] == 0.0
    assert m.tick(2.0) == []


def test_reasoner_describe_mode():
    # No endpoint: empty description, caller says fallback.
    out = Reasoner(set()).suggest_goal(
        None, {"task": "describe", "prompt": "describe him"})
    assert out["action"] == "describe" and out["description"] == ""
    # Endpoint returns plain spoken text.
    r = Reasoner(set(), lambda frame, prompt: "A blue shirt, master.")
    out = r.suggest_goal("frame64", {"task": "describe",
                                     "prompt": "describe him"})
    assert out["description"] == "A blue shirt, master."
    # Velocity in a describe reply is rejected.
    assert validate_description(
        {"description": "hi", "cmd_vel": 1})["description"] == ""
    assert description_from_reply(out) == "A blue shirt, master."
