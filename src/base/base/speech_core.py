"""Speech backend selection + Fish payload. Pure, unit-tested.

Fish Audio TTS: POST https://api.fish.audio/v1/tts, Bearer key,
`model` header, JSON body, raw audio bytes back (no JSON wrapper).
Key comes from FISH_API_KEY env only, never from code or repo.
Piper is the offline fallback so alarm phrases work with no network.
"""
MAX_TEXT = 300
FISH_URL = "https://api.fish.audio/v1/tts"
DEFAULT_FISH_MODEL = "s3-pro"


def clean_text(text, max_len=MAX_TEXT):
    text = " ".join(str(text or "").split())
    return text[:max_len].strip()


def fish_payload(text, voice_id=None):
    payload = {"text": clean_text(text), "format": "wav"}
    if voice_id:
        payload["reference_id"] = voice_id
    return payload


def fish_headers(api_key, model=DEFAULT_FISH_MODEL):
    return {"Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "model": model or DEFAULT_FISH_MODEL}


def choose_backend(env, piper_available):
    """env: mapping like os.environ. Returns 'fish'|'piper'|None."""
    if (env.get("FISH_API_KEY") or "").strip():
        return "fish"
    return "piper" if piper_available else None


def speak(text, env, fish_fn, piper_fn, piper_available=True):
    """Try Fish when key set, fall back to Piper on any failure.

    fish_fn(text)->bool played, piper_fn(text)->bool played.
    Returns backend that spoke, or None. Never raises.
    """
    text = clean_text(text)
    if not text:
        return None
    backend = choose_backend(env, piper_available)
    if backend == "fish":
        try:
            if fish_fn(text):
                return "fish"
        except Exception:
            pass
        backend = "piper" if piper_available else None
    if backend == "piper":
        try:
            if piper_fn(text):
                return "piper"
        except Exception:
            pass
    return None
