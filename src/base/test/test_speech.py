from base.speech_core import (choose_backend, clean_text, fish_headers,
                              fish_payload, speak)

def test_clean_caps_and_collapses():
    assert clean_text("  hello   world ") == "hello world"
    assert len(clean_text("x" * 999)) == 300
    assert clean_text(None) == ""

def test_fish_payload_and_headers():
    assert fish_payload("hi") == {"text": "hi", "format": "wav"}
    assert fish_payload("hi", "voice1")["reference_id"] == "voice1"
    h = fish_headers("secret", "s3-pro")
    assert h["Authorization"] == "Bearer secret" and h["model"] == "s3-pro"

def test_backend_selection():
    assert choose_backend({"FISH_API_KEY": "k"}, True) == "fish"
    assert choose_backend({}, True) == "piper"
    assert choose_backend({"FISH_API_KEY": " "}, False) is None

def test_speak_fish_success_no_piper():
    calls = []
    used = speak("hi", {"FISH_API_KEY": "k"},
                 lambda t: calls.append(("fish", t)) or True,
                 lambda t: calls.append(("piper", t)) or True)
    assert used == "fish" and calls == [("fish", "hi")]

def test_speak_fish_failure_falls_back_to_piper():
    def boom(t): raise OSError("offline")
    assert speak("alarm", {"FISH_API_KEY": "k"}, boom,
                 lambda t: True) == "piper"
    assert speak("alarm", {"FISH_API_KEY": "k"}, lambda t: False,
                 lambda t: True) == "piper"

def test_speak_no_backend_and_empty():
    assert speak("hi", {}, lambda t: True, lambda t: True,
                 piper_available=False) is None
    assert speak("   ", {"FISH_API_KEY": "k"}, lambda t: True,
                 lambda t: True) is None
    assert speak("hi", {}, lambda t: True,
                 lambda t: (_ for _ in ()).throw(OSError())) is None
