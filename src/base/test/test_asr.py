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
    rec, why = load_recognizer({"HOME": "/nonexistent-home-xyz"})
    assert rec is None and "SenseVoice model not found" in why
    assert ".cache/huggingface" in why  # searched roots named
    rec, why = load_recognizer({"SENSEVOICE_MODEL": "/nope/model.onnx"})
    assert rec is None and "not found: /nope/model.onnx" in why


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


def _mk_model(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(b"onnx")
    open(os.path.join(os.path.dirname(path), "tokens.txt"),
         "w").write("tok")


def test_discovery_aiko_hf_cache_reused(tmp_path=None):
    import tempfile
    from base.asr_core import find_sensevoice_model
    with tempfile.TemporaryDirectory() as home:
        hf = os.path.join(
            home, ".cache", "huggingface", "hub",
            "models--csukuangfj--sherpa-onnx-sense-voice-zh-en-ja-ko-yue",
            "snapshots", "abc123", "model.int8.onnx")
        _mk_model(hf)
        model, tokens, roots = find_sensevoice_model({"HOME": home})
        assert model == hf
        assert tokens == os.path.join(os.path.dirname(hf), "tokens.txt")


def test_discovery_order_aurora_before_hf_and_env_wins():
    import tempfile
    from base.asr_core import find_sensevoice_model
    with tempfile.TemporaryDirectory() as home:
        hf = os.path.join(home, ".cache", "huggingface", "hub",
                          "models--x--sense-voice", "snapshots", "h",
                          "model.int8.onnx")
        _mk_model(hf)
        local = os.path.join(home, "AuRoRA", "models", "sense-voice",
                             "model.int8.onnx")
        _mk_model(local)
        model, _, _ = find_sensevoice_model({"HOME": home})
        assert model == local          # AuRoRA/models first
        env_model = os.path.join(home, "elsewhere", "model.int8.onnx")
        _mk_model(env_model)
        model, tokens, _ = find_sensevoice_model(
            {"HOME": home, "SENSEVOICE_MODEL": env_model})
        assert model == env_model      # env wins over discovery
        assert tokens.endswith("tokens.txt")


def test_discovery_requires_tokens_beside():
    import tempfile
    from base.asr_core import find_sensevoice_model
    with tempfile.TemporaryDirectory() as home:
        bare = os.path.join(home, "AuRoRA", "models", "x",
                            "model.int8.onnx")
        os.makedirs(os.path.dirname(bare))
        open(bare, "wb").write(b"onnx")   # no tokens.txt
        model, _, roots = find_sensevoice_model({"HOME": home})
        assert model is None and roots


def test_venv_sherpa_injection_aiko_fallback():
    import sys
    import tempfile
    from base.asr_core import import_sherpa, venv_site_packages
    if "sherpa_onnx" in sys.modules:
        del sys.modules["sherpa_onnx"]
    with tempfile.TemporaryDirectory() as home:
        # AuRoRA .venv exists but has no sherpa; Aiko venv does.
        for who in ("AuRoRA", "Aiko-chan"):
            sp = os.path.join(home, who, ".venv", "lib", "python3.12",
                              "site-packages")
            os.makedirs(sp)
        sp = os.path.join(home, "Aiko-chan", ".venv", "lib",
                          "python3.12", "site-packages")
        pkg = os.path.join(sp, "sherpa_onnx")
        os.makedirs(pkg)
        open(os.path.join(pkg, "__init__.py"), "w").write(
            "MARKER = 'aiko-venv'\n")
        sps = venv_site_packages({"HOME": home},
                                 here="/nonexistent/x/asr_core.py")
        assert sps[0].startswith(os.path.join(home, "AuRoRA"))
        mod, source = import_sherpa({"HOME": home},
                                    here="/nonexistent/x/asr_core.py")
        assert mod is not None and mod.MARKER == "aiko-venv"
        assert "Aiko-chan" in source
        # clean up so other tests see no sherpa
        del sys.modules["sherpa_onnx"]
        if sp in sys.path:
            sys.path.remove(sp)


def test_missing_pieces_exact_messages():
    from base.asr_core import asr_missing_pieces
    missing, info = asr_missing_pieces(
        {"HOME": "/nonexistent-home-xyz"},
        here="/nonexistent/x/asr_core.py")
    joined = "; ".join(missing)
    assert "SenseVoice model not found" in joined
    assert ".cache/huggingface" in joined
    assert "sherpa_onnx not installed" in joined
    assert "not setup" not in joined
