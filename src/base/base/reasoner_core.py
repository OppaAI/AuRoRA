"""Cosmos3-Edge reasoner suggestion validation. Pure, tested.
Output goal suggestion only. Velocity fields are rejected outright."""
import json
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

def build_chat_payload(frame, prompt, model="cosmos3-edge"):
    """Translate (frame, prompt) -> OpenAI chat-completions payload.
    Frame is base64 JPEG (camera_frame) or a data URI; None = text only."""
    content = [{"type": "text", "text": prompt}]
    if frame:
        url = frame if str(frame).startswith("data:") else \
            "data:image/jpeg;base64," + str(frame)
        content.append({"type": "image_url", "image_url": {"url": url}})
    return {"model": model, "max_tokens": 512, "messages": [
        {"role": "system", "content":
         "You are AuRoRA, a home robot scene reasoner. Never output "
         "velocity or motor commands."},
        {"role": "user", "content": content}]}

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
