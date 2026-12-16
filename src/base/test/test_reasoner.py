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
