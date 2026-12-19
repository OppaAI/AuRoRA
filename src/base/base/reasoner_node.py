"""Cosmos3-Edge reasoner (Embedl on Orin Nano, 54.7 tok/s measured).

Wiring, either:
- REASONER_SOCKET=<path>: Embedl serve Unix socket, OpenAI chat
  completions over AF_UNIX (POST /v1/chat/completions, model
  REASONER_MODEL default "cosmos3-edge"). Takes precedence.
- REASONER_ENDPOINT=<url>: legacy TCP HTTP, POSTs JSON
  {"prompt": ..., "frame": ...}, expects raw text or {"text": ...}.
- Neither set: default Embedl socket
  ~/.embedl/run/nvidia--cosmos3-edge--orin-nano-super/embedl.sock
  (base.launch.py autostarts Embedl unless embedl:=false).
Connects per request, so a socket appearing after launch (autostart
still loading the model) is picked up on the next request. Socket
missing/down: answers "wait" — never guesses a goal, never velocity.
ROS topics: in  reasoner_context (std_msgs/String, JSON context)
            out reasoner_suggestion (std_msgs/String, JSON suggestion)
"""
import http.client
import json
import logging
import os
import socket
import urllib.request

from .embedl_autostart import default_socket_path
from .reasoner_core import (build_chat_payload, build_prompt,
                            parse_chat_response, validate_chat,
                            validate_description, validate_suggestion)

log = logging.getLogger("aurora.reasoner")


def http_client(endpoint, timeout=30.0, opener=None):
    """Return client(frame, prompt) -> raw model output text."""
    open_fn = opener or urllib.request.urlopen

    def client(frame, prompt):
        body = json.dumps({"prompt": prompt, "frame": frame}).encode()
        req = urllib.request.Request(
            endpoint, data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with open_fn(req, timeout=timeout) as resp:
            raw = resp.read().decode()
        try:
            data = json.loads(raw)
        except ValueError:
            return raw
        if isinstance(data, dict) and "text" in data:
            return data["text"]
        return data

    return client


class UnixHTTPConnection(http.client.HTTPConnection):
    """HTTPConnection over an AF_UNIX socket (Embedl serve)."""
    def __init__(self, socket_path, timeout=30.0):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def socket_client(socket_path, model="cosmos3-edge", timeout=30.0,
                  connection_factory=None):
    """Return client(frame, prompt) -> raw model output text, via
    OpenAI chat completions over the Embedl Unix socket."""
    factory = connection_factory or UnixHTTPConnection

    def _post(payload):
        body = json.dumps(payload).encode()
        conn = factory(socket_path, timeout=timeout)
        try:
            conn.request("POST", "/v1/chat/completions", body=body,
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            return resp.status, resp.read().decode()
        finally:
            conn.close()

    def client(frame, prompt):
        # Attempt chain on HTTP 400 (payload rejected): full payload,
        # then no system message, then text-only. Minimal text-only
        # payload is proven live against Embedl; image/system parts
        # are the suspects. Every rejection body is logged in full
        # (bounded) so the next failure is diagnosable, not "...".
        attempts = [(frame, prompt, True)]
        if frame:
            attempts.append((frame, prompt, False))
            attempts.append((None, prompt + "\n[The image could not "
                             "be processed by the vision server. "
                             "Answer from text only; if asked to "
                             "describe what you see, say plainly "
                             "that you cannot see the image yet.]",
                             False))
        else:
            attempts.append((None, prompt, False))
        last = ""
        for i, (fr, pr, system) in enumerate(attempts):
            status, raw = _post(build_chat_payload(
                fr, pr, model, system=system))
            if status == 200:
                if i:
                    log.warning("reasoner payload attempt %d/%d "
                                "succeeded after HTTP 400 fallback",
                                i + 1, len(attempts))
                return parse_chat_response(json.loads(raw))
            last = raw[:500]
            log.warning("reasoner socket HTTP %d attempt %d/%d: %s",
                        status, i + 1, len(attempts), last)
            if status != 400:
                break
        raise OSError(f"reasoner socket HTTP {status}: {last}")

    return client


class Reasoner:
    def __init__(self, places, client=None, transport="none"):
        self.places = places
        self.client = client
        self.transport = transport

    def suggest_goal(self, frame, context):
        task = context.get("task") if isinstance(context, dict) else None
        describe = task == "describe"
        chat = task == "chat"
        if self.client is None:
            if chat:
                return {"action": "chat", "reply": "",
                        "reason": "reasoner endpoint not configured"}
            if describe:
                return {"action": "describe", "description": "",
                        "reason": "reasoner endpoint not configured"}
            return {"action": "wait", "place": None,
                    "reason": "reasoner endpoint not configured"}
        prompt = context.get("prompt") if (describe or chat) else None
        try:
            raw = self.client(frame, prompt or build_prompt(context))
        except Exception as exc:  # endpoint down must not crash nav
            if chat:
                return {"action": "chat", "reply": "",
                        "reason": f"reasoner endpoint error: {exc}"[:600]}
            if describe:
                return {"action": "describe", "description": "",
                        "reason": f"reasoner endpoint error: {exc}"[:600]}
            return {"action": "wait", "place": None,
                    "reason": f"reasoner endpoint error: {exc}"[:600]}
        if chat:
            return validate_chat(raw)
        if describe:
            return validate_description(raw)
        return validate_suggestion(raw, self.places)


def reasoner_from_env(places, env=None):
    env = os.environ if env is None else env
    sock = (env.get("REASONER_SOCKET") or "").strip()
    endpoint = (env.get("REASONER_ENDPOINT") or "").strip()
    model = (env.get("REASONER_MODEL") or "").strip() or "cosmos3-edge"
    if sock:  # explicit socket wins: Embedl serve has no TCP port
        log.info("reasoner via Unix socket %s model %s", sock, model)
        return Reasoner(places, socket_client(sock, model=model),
                        transport=f"socket {sock}")
    if endpoint:
        log.info("reasoner via HTTP endpoint %s", endpoint)
        return Reasoner(places, http_client(endpoint),
                        transport=f"endpoint {endpoint}")
    # Default Embedl socket (launch autostarts it). Per-request
    # connect: a late-appearing socket works without a restart.
    sock = default_socket_path(env.get("HOME") or None)
    log.info("reasoner via default Embedl socket %s model %s",
             sock, model)
    return Reasoner(places, socket_client(sock, model=model),
                    transport=f"socket {sock} (default)")


try:
    import rclpy
    from rclpy.node import Node
    from std_msgs.msg import String
except ImportError:
    rclpy = None

if rclpy:
    class ReasonerNode(Node):
        def __init__(self, places=()):
            super().__init__("reasoner_node")
            self.reasoner = reasoner_from_env(set(places))
            self.get_logger().info(
                f"reasoner transport: {self.reasoner.transport}")
            self.pub = self.create_publisher(String, "reasoner_suggestion", 10)
            self.create_subscription(String, "reasoner_context",
                                     self.on_context, 10)

        def on_context(self, msg):
            try:
                context = json.loads(msg.data)
            except ValueError:
                context = {"raw": msg.data}
            places = context.get("places") or []
            if places:
                self.reasoner.places = set(places)
            suggestion = self.reasoner.suggest_goal(
                context.get("frame"), context)
            out = String()
            out.data = json.dumps(suggestion)
            self.pub.publish(out)


def main():
    if rclpy is None:
        raise SystemExit("rclpy required (ROS 2 Jazzy)")
    rclpy.init()
    rclpy.spin(ReasonerNode())
    rclpy.shutdown()
