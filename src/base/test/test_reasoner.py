from base.reasoner_core import validate_suggestion
def test_valid_go():
    assert validate_suggestion('{"action":"go","place":"kitchen","reason":"clear"}',{"kitchen"})["action"]=="go"
def test_velocity_rejected():
    assert validate_suggestion({"action":"go","place":"kitchen","cmd_vel":1},{"kitchen"})["action"]=="wait"
def test_unknown_place():
    assert validate_suggestion({"action":"go","place":"mars"},{"kitchen"})["action"]=="wait"
import io, json
from base.reasoner_node import Reasoner, http_client
def test_no_endpoint_waits():
    assert Reasoner({"kitchen"}).suggest_goal(None, {})["action"] == "wait"
def test_http_client_roundtrip():
    def opener(req, timeout=None):
        body = json.loads(req.data)
        assert "Never output velocity" in body["prompt"]
        return io.BytesIO(json.dumps(
            {"text": '{"action":"go","place":"kitchen","reason":"clear"}'}
        ).encode())
    r = Reasoner({"kitchen"}, http_client("http://jetson/reason", opener=opener))
    assert r.suggest_goal(None, {})["action"] == "go"
def test_endpoint_error_waits():
    def boom(frame, prompt): raise OSError("down")
    assert Reasoner({"kitchen"}, boom).suggest_goal(None, {})["action"] == "wait"

# --- Embedl Unix socket transport ---
import os, socket, tempfile, threading
from base.reasoner_core import build_chat_payload, parse_chat_response
from base.reasoner_node import reasoner_from_env, socket_client

def test_chat_payload_text_and_image():
    p = build_chat_payload(None, "hi")
    assert p["model"] == "cosmos3-edge" and p["max_tokens"] == 256
    assert set(p) == {"model", "max_tokens", "messages"}
    assert p["messages"][1]["content"] == [{"type": "text", "text": "hi"}]
    p = build_chat_payload("QUJD", "look", model="m2")
    # image part first (Edge-LLM documented order), text second
    img = p["messages"][1]["content"][0]
    assert img == {"type": "image_url", "image_url":
                   {"url": "data:image/jpeg;base64,QUJD"}}
    assert p["messages"][1]["content"][1] == {"type": "text",
                                              "text": "look"}
    p = build_chat_payload("data:image/png;base64,QUJD", "look")
    assert p["messages"][1]["content"][0]["image_url"]["url"].startswith(
        "data:image/png")
    # no-system variant is the HTTP 400 fallback shape
    p = build_chat_payload(None, "hi", system=False)
    assert [m["role"] for m in p["messages"]] == ["user"]

def test_parse_chat_response():
    data = {"choices": [{"message": {"content": "hello"}}]}
    assert parse_chat_response(data) == "hello"
    try:
        parse_chat_response({"nope": 1}); assert False
    except ValueError:
        pass

def _unix_http_server(path, handler):
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path); srv.listen(1)
    def run():
        conn, _ = srv.accept()
        req = b""
        while b"\r\n\r\n" not in req:
            req += conn.recv(65536)
        head, _, body = req.partition(b"\r\n\r\n")
        length = int([l for l in head.split(b"\r\n")
                      if l.lower().startswith(b"content-length")][0]
                     .split(b":")[1])
        while len(body) < length:
            body += conn.recv(65536)
        status, payload = handler(head, json.loads(body))
        data = json.dumps(payload).encode()
        conn.sendall(b"HTTP/1.1 %d OK\r\nContent-Type: application/json"
                     b"\r\nContent-Length: %d\r\n\r\n" % (status, len(data))
                     + data)
        conn.close(); srv.close()
    threading.Thread(target=run, daemon=True).start()
    return srv

def test_socket_client_roundtrip_goal_and_image():
    seen = {}
    def handler(head, body):
        seen["head"] = head; seen["body"] = body
        return 200, {"choices": [{"message": {"content":
            '{"action":"go","place":"kitchen","reason":"clear"}'}}]}
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "embedl.sock")
        _unix_http_server(path, handler)
        r = Reasoner({"kitchen"}, socket_client(path))
        out = r.suggest_goal("QUJD", {})
    assert out["action"] == "go" and out["place"] == "kitchen"
    assert b"POST /v1/chat/completions" in seen["head"]
    assert seen["body"]["model"] == "cosmos3-edge"
    assert seen["body"]["messages"][1]["content"][0]["type"] == "image_url"

def test_socket_chat_and_describe_modes():
    replies = iter(["a short man with glasses, blue shirt",
                    "hello master"])
    def handler(head, body):
        return 200, {"choices": [{"message": {"content": next(replies)}}]}
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "embedl.sock")
        # one connection per request: restart server each time
        _unix_http_server(path, handler)
        r = Reasoner(set(), socket_client(path))
        out = r.suggest_goal(None, {"task": "describe",
                                    "prompt": "describe him"})
        assert out["action"] == "describe"
        assert "glasses" in out["description"]
        os.unlink(path)
        _unix_http_server(path, handler)
        out = r.suggest_goal(None, {"task": "chat", "prompt": "hi"})
        assert out == {"action": "chat", "reply": "hello master",
                       "reason": "ok"}

def test_socket_precedence_and_missing_socket_fallback():
    r = reasoner_from_env({"kitchen"}, env={
        "REASONER_SOCKET": "/nonexistent/embedl.sock",
        "REASONER_ENDPOINT": "http://127.0.0.1:9/reason"})
    assert r.client is not None
    # missing socket file: wait, never crash, never velocity
    out = r.suggest_goal(None, {})
    assert out["action"] == "wait" and "error" in out["reason"]
    # neither env set: default Embedl socket under HOME; missing
    # socket waits, and a socket appearing later (autostart race)
    # is picked up per-request without recreating the reasoner
    with tempfile.TemporaryDirectory() as home:
        r = reasoner_from_env({"kitchen"}, env={"HOME": home})
        assert r.client is not None
        assert r.suggest_goal(None, {})["action"] == "wait"
        sock_dir = os.path.join(
            home, ".embedl", "run",
            "nvidia--cosmos3-edge--orin-nano-super")
        os.makedirs(sock_dir)
        def handler(head, body):
            return 200, {"choices": [{"message": {"content":
                "a kitchen counter"}}]}
        _unix_http_server(os.path.join(sock_dir, "embedl.sock"),
                          handler)
        out = r.suggest_goal(None, {"task": "describe",
                                    "prompt": "describe"})
        assert out["action"] == "describe"
        assert "kitchen" in out["description"]


def test_chat_payload_includes_env_soul(tmp_path, monkeypatch):
    import base.reasoner_core as rc
    soul = tmp_path / "SOUL.md"
    soul.write_text("SOULTEXTMARKER polite persona")
    monkeypatch.setenv("AUROA_SOUL_MD", str(soul))
    rc._SOUL_CACHE = None
    try:
        p = rc.build_chat_payload(None, "hi")
        system = p["messages"][0]["content"]
        assert system.startswith("SOULTEXTMARKER polite persona")
        assert "Never output velocity" in system
    finally:
        rc._SOUL_CACHE = None


def test_chat_payload_no_soul_when_absent(tmp_path, monkeypatch):
    import base.reasoner_core as rc
    monkeypatch.setenv("AUROA_SOUL_MD", str(tmp_path / "missing.md"))
    monkeypatch.setattr(rc.Path, "home", staticmethod(lambda: tmp_path))
    def _raise(_name):
        raise RuntimeError("no share")
    monkeypatch.setattr(
        "ament_index_python.packages.get_package_share_directory",
        _raise, raising=False)
    rc._SOUL_CACHE = None
    try:
        p = rc.build_chat_payload(None, "hi")
        assert p["messages"][0]["content"].startswith("You are AuRoRA")
    finally:
        rc._SOUL_CACHE = None


def test_socket_400_fallback_chain_and_error_body():
    bodies = []
    def handler(head, body):
        bodies.append(body)
        if len(bodies) < 3:
            return 400, {"error": {"message": "bad image payload xyz"}}
        return 200, {"choices": [{"message": {"content":
            "cannot see the image yet"}}]}
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "embedl.sock")
        # server accepts one connection; restart between attempts by
        # using a 3-connection variant inline
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path); srv.listen(3)
        def run():
            for _ in range(3):
                conn, _ = srv.accept()
                req = b""
                while b"\r\n\r\n" not in req:
                    req += conn.recv(65536)
                head, _, body = req.partition(b"\r\n\r\n")
                length = int([l for l in head.split(b"\r\n")
                              if l.lower().startswith(b"content-length")]
                             [0].split(b":")[1])
                while len(body) < length:
                    body += conn.recv(65536)
                status, payload = handler(head, json.loads(body))
                data = json.dumps(payload).encode()
                conn.sendall(b"HTTP/1.1 %d OK\r\nContent-Type: "
                             b"application/json\r\nContent-Length: "
                             b"%d\r\n\r\n" % (status, len(data)) + data)
                conn.close()
            srv.close()
        threading.Thread(target=run, daemon=True).start()
        r = Reasoner(set(), socket_client(path))
        out = r.suggest_goal("QUJD", {"task": "describe",
                                      "prompt": "describe him"})
    assert out["action"] == "describe"
    assert "cannot see" in out["description"]
    assert len(bodies) == 3
    assert bodies[0]["messages"][0]["role"] == "system"
    assert bodies[1]["messages"][0]["role"] == "user"
    # final attempt is text-only and honest about the dropped image
    assert bodies[2]["messages"][0]["content"] == [
        {"type": "text", "text": bodies[2]["messages"][0]["content"][0]["text"]}]
    assert "cannot see the image" in \
        bodies[2]["messages"][0]["content"][0]["text"]
