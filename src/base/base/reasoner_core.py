"""Cosmos3-Edge reasoner suggestion validation. Pure, tested.
Output goal suggestion only. Velocity fields are rejected outright."""
import json
import os
from pathlib import Path

ACTIONS={"go","wait","ask_human","return_dock"}
def build_prompt(context):
    return ("You are a home robot scene reasoner. Reply JSON only: "
      '{"action":"go|wait|ask_human|return_dock","place":str|null,'
      '"reason":str}. Never output velocity. Context: ' + json.dumps(context))
def validate_description(data):
    """VLM describe reply -> spoken text. Plain text, or a dict with
    description/text/reason. Velocity fields rejected as always."""
    if isinstance(data, dict):
        if any(k in data for k in ("velocity", "cmd_vel", "linear_x",
                                   "angular_z")):
            return {"action": "describe", "description": "",
                    "reason": "rejected: velocity in describe reply"}
        data = (data.get("description") or data.get("text")
                or data.get("reason") or "")
    text = str(data).strip()
    if text.startswith("{"):
        try:
            return validate_description(json.loads(text))
        except ValueError:
            pass
    return {"action": "describe", "description": text[:300],
            "reason": "ok" if text else "empty describe reply"}
def validate_chat(data):
    """Chat reply -> {action:chat, reply}. Velocity rejected."""
    if isinstance(data, dict):
        if any(k in data for k in ("velocity", "cmd_vel", "linear_x",
                                   "angular_z")):
            return {"action": "chat", "reply": "",
                    "reason": "rejected: velocity in chat reply"}
        data = (data.get("reply") or data.get("text")
                or data.get("description") or data.get("reason") or "")
    text = str(data).strip()
    if text.startswith("{"):
        try:
            return validate_chat(json.loads(text))
        except ValueError:
            pass
    return {"action": "chat", "reply": text[:500],
            "reason": "ok" if text else "empty chat reply"}
def validate_suggestion(data, places):
    if isinstance(data,str):
        try: data=json.loads(data)
        except ValueError: return {"action":"wait","place":None,"reason":"unparseable reasoner output"}
    if not isinstance(data,dict) or any(k in data for k in ("velocity","cmd_vel","linear_x","angular_z")):
        return {"action":"wait","place":None,"reason":"rejected: velocity or bad shape"}
    action=data.get("action")
    if action not in ACTIONS:
        return {"action":"wait","place":None,"reason":"unknown action"}
    place=data.get("place")
    if action=="go" and place not in places:
        return {"action":"wait","place":None,"reason":f"unknown place {place}"}
    return {"action":action,"place":place if action=="go" else None,
            "reason":str(data.get("reason",""))[:200]}

_SOUL_CACHE = None


def _load_soul():
    """SOUL.md persona text (cached): $AUROA_SOUL_MD, ~/.agi/SOUL.md, then
    the installed package-share config/SOUL.md. Empty string if absent."""
    global _SOUL_CACHE
    if _SOUL_CACHE is not None:
        return _SOUL_CACHE
    candidates = []
    env_path = os.environ.get("AUROA_SOUL_MD", "").strip()
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.append(Path.home() / ".agi" / "SOUL.md")
    try:
        from ament_index_python.packages import get_package_share_directory
        candidates.append(Path(get_package_share_directory("base"))
                          / "config" / "SOUL.md")
    except Exception:
        pass
    text = ""
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            break
    _SOUL_CACHE = text
    return text


def _system_prompt():
    hard = ("You are AuRoRA, a home robot scene reasoner. Never output "
            "velocity or motor commands. Always reply in exactly the "
            "JSON format requested by the task.")
    soul = _load_soul()
    return (soul + "\n\n" + hard) if soul else hard


def _shrink_frame(frame):
    """Base64 JPEG -> smaller base64 JPEG (max 512px) when PIL is
    available. A full 640x480+ frame can exceed the vision engine
    per-image token profile and get HTTP 400; describe needs shape
    and clothing, not pixels. Any failure returns the original."""
    try:
        import base64 as _b64
        import io
        from PIL import Image
        raw = _b64.b64decode(frame)
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        if max(img.size) <= 512:
            return frame
        img.thumbnail((512, 512))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return _b64.b64encode(buf.getvalue()).decode()
    except Exception:
        return frame


def build_chat_payload(frame, prompt, model="cosmos3-edge",
                       system=True, max_tokens=256):
    """Translate (frame, prompt) -> minimal OpenAI chat payload.
    Frame is base64 JPEG (camera_frame) or a data URI; None = text
    only. Image part first (TensorRT Edge-LLM documented order);
    no optional fields beyond model/messages/max_tokens — the
    Embedl server rejects payloads it does not like with HTTP 400
    and text-only minimal payload is proven live."""
    content = []
    if frame:
        frame = str(frame).strip()
        if frame.startswith("data:"):
            url = frame
        else:
            url = "data:image/jpeg;base64," + _shrink_frame(frame)
        content.append({"type": "image_url", "image_url": {"url": url}})
    content.append({"type": "text", "text": prompt})
    messages = []
    if system:
        messages.append({"role": "system", "content": _system_prompt()})
    messages.append({"role": "user", "content": content})
    return {"model": model, "max_tokens": max_tokens,
            "messages": messages}

def parse_chat_response(data):
    """OpenAI chat response dict -> message content text."""
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ValueError(f"bad chat response shape: {str(data)[:200]}")
    if isinstance(content, list):  # content parts
        content = "".join(part.get("text", "") for part in content
                          if isinstance(part, dict))
    return str(content)
