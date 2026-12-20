"""Tests for narrate_core: spoken scene description + gating."""
import json

from base.narrate_core import (NarrateParams, Narrator, describe_scene,
                               parse_detections)


def _person(dist=2.2, bearing=-30.0, conf=0.9):
    return {"label": "person", "confidence": conf,
            "bearing_deg": bearing, "distance_m": dist}


def test_parse_detections_formats_and_filter():
    assert parse_detections(json.dumps(_person()))[0]["label"] == "person"
    assert parse_detections({"detections": [
        _person(conf=0.6), _person(conf=0.95)]})[0]["confidence"] == 0.95
    assert parse_detections(_person(conf=0.2)) == []
    assert parse_detections("not json") == []
    assert parse_detections(None) == []


def test_describe_scene_words():
    text = describe_scene([_person()], nearest_m=1.2)
    assert "person 2.2 meters to the right" in text
    assert "obstacle 1.2 meters ahead" in text
    assert describe_scene([], cliff=True).startswith("Warning")
    assert describe_scene([]) == "I see nothing nearby."


def test_narration_after_one_metre_travel():
    n = Narrator(NarrateParams(speak_distance_m=1.0,
                               min_interval_s=6.0, max_interval_s=20.0))
    n.on_detection(json.dumps({"detections": [_person()]}))
    assert n.tick(0.0) is None        # first cycle arms only
    n.on_vel(0.2)
    assert n.tick(1.0) is None        # 0.2 m so far
    assert n.tick(5.0) is None        # 1.0 m but < min interval
    text = n.tick(6.0)                # min interval passed
    assert text is not None and "person" in text


def test_no_speech_when_stationary():
    n = Narrator(NarrateParams(speak_distance_m=1.0,
                               min_interval_s=1.0, max_interval_s=20.0))
    assert n.tick(0.0) is None
    n.on_vel(0.0)
    assert n.tick(5.0) is None
    assert n.tick(10.0) is None


def test_hazard_warns_immediately_once():
    n = Narrator(NarrateParams(speak_distance_m=10.0,
                               min_interval_s=100.0, max_interval_s=1000.0))
    n.tick(0.0)
    n.on_nearest(0.4)
    text = n.tick(1.0)
    assert text is not None and "obstacle" in text
    assert n.tick(2.0) is None        # same hazard, not repeated
    n.on_nearest(2.0)
    assert n.tick(3.0) is None
    n.on_nearest(0.4)
    assert n.tick(4.0) is not None    # new hazard episode warns again
