import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from base.asr_core import (VadSegmenter, frame_rms, heard_json,
                           map_command, normalize, parse_heard)
from base.asr_node import load_recognizer, silero_confirms


def test_frame_rms():
    assert frame_rms([]) == 0.0
    assert abs(frame_rms([0.5, -0.5]) - 0.5) < 1e-9


def test_vad_segments_speech():
    vad = VadSegmenter(min_speech_frames=2, hangover_frames=3)
    assert vad.feed_rms(0.001) is None          # silence
    assert vad.feed_rms(0.05) is None           # loud 1
    assert vad.feed_rms(0.05) is None           # loud 2 -> speaking
    assert vad.speaking
    assert vad.feed_rms(0.05) is None
    assert vad.feed_rms(0.0) is None
    assert vad.feed_rms(0.0) is None
    utterance = vad.feed_rms(0.0)               # hangover done
    assert utterance and len(utterance) > 480
    assert not vad.speaking


def test_vad_ignores_short_noise():
    vad = VadSegmenter(min_speech_frames=3, hangover_frames=2)
    assert vad.feed_rms(0.09) is None
    assert vad.feed_rms(0.0) is None
    assert not vad.speaking


def test_vad_max_length_cap():
    vad = VadSegmenter(min_speech_frames=1, max_s=0.1)
    assert vad.feed_rms(0.05) is None
    utterance = None
    for _ in range(20):
        utterance = vad.feed_rms(0.05) or utterance
    assert utterance is not None


def test_vad_reset_mutes():
    vad = VadSegmenter(min_speech_frames=1)
    vad.feed_rms(0.05)
    assert vad.speaking
    vad.reset()
    assert not vad.speaking
    assert vad.feed_rms(0.0) is None


def test_commands():
    assert map_command("Come here!") == [
        {"topic": "find_master", "type": "bool", "value": True}]
    assert map_command("find me please")[0]["value"] is True
    assert map_command("stop") == [
        {"topic": "find_master", "type": "bool", "value": False}]
    assert map_command("look around the room")[0]["topic"] == "look_around"
    describe = map_command("describe me")
    assert [a["topic"] for a in describe] == [
        "look_around", "reasoner_context"]
    assert map_command("what is the weather") == []
    assert map_command("") == []


def test_stop_wins_over_come_here():
    actions = map_command("stop, don't come here")
    assert actions == [
        {"topic": "find_master", "type": "bool", "value": False}]


def test_chinese_japanese_variants():
    assert map_command("过来")[0]["value"] is True
    assert map_command("停下")[0]["value"] is False
    assert map_command("周りを見て")[0]["topic"] == "look_around"


def test_heard_json_roundtrip():
    payload = heard_json("come here", language="en")
    assert json.loads(payload) == {"text": "come here", "language": "en"}
    assert parse_heard(payload) == "come here"
    assert parse_heard("plain text") == "plain text"
    assert normalize("Come, HERE.") == "come here"


def test_missing_model_graceful():
    rec, why = load_recognizer({})
    assert rec is None and "SENSEVOICE_MODEL" in why
    rec, why = load_recognizer({"SENSEVOICE_MODEL": "/nope/model.onnx"})
    assert rec is None and "not found" in why


def test_silero_unset_passes():
    assert silero_confirms([0.0] * 480, env={}) is True


def test_mic_gain_env():
    from base.asr_core import mic_gain
    assert mic_gain({}) == 1.0
    assert mic_gain({"MIC_GAIN": "8"}) == 8.0
    assert mic_gain({"MIC_GAIN": "0.5"}) == 0.5
    assert mic_gain({"MIC_GAIN": "loud"}) == 1.0
    assert mic_gain({"MIC_GAIN": "0"}) == 1.0
    assert mic_gain({"MIC_GAIN": "-3"}) == 1.0
    assert mic_gain({"MIC_GAIN": "9999"}) == 64.0


def test_apply_gain_clips():
    from base.asr_core import apply_gain, gain_int16
    assert apply_gain([0.01, -0.01], 8) == [0.08, -0.08]
    clipped = apply_gain([0.5, -0.5, 1.0], 8)
    assert clipped[0] == 32767 / 32768 and clipped[1] == -1.0
    assert apply_gain([0.25], 1.0) == [0.25]
    assert gain_int16([100, -100], 8) == [800, -800]
    assert gain_int16([10000, -10000], 8) == [32767, -32768]
    assert gain_int16([123], 1.0) == [123]
