"""Cosmos3-Edge reasoner (Embedl, 88 tok/s Orin Nano measured).

Wiring: set REASONER_ENDPOINT to the Embedl local HTTP endpoint on
the Jetson. The client POSTs JSON {"prompt": ..., "frame": ...} and
expects the model's JSON suggestion back (raw text or {"text": ...}).
Without an endpoint the node still runs and answers "wait" — it never
guesses a goal, and never publishes velocity.
ROS topics: in  reasoner_context (std_msgs/String, JSON context)
            out reasoner_suggestion (std_msgs/String, JSON suggestion)
"""
import json
import os
import urllib.request

from .reasoner_core import (build_prompt, validate_chat,
                            validate_description, validate_suggestion)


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


class Reasoner:
    def __init__(self, places, client=None):
        self.places = places
        self.client = client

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
                        "reason": f"reasoner endpoint error: {exc}"[:200]}
            if describe:
                return {"action": "describe", "description": "",
                        "reason": f"reasoner endpoint error: {exc}"[:200]}
            return {"action": "wait", "place": None,
                    "reason": f"reasoner endpoint error: {exc}"[:200]}
        if chat:
            return validate_chat(raw)
        if describe:
            return validate_description(raw)
        return validate_suggestion(raw, self.places)


def reasoner_from_env(places):
    endpoint = os.environ.get("REASONER_ENDPOINT", "").strip()
    client = http_client(endpoint) if endpoint else None
    return Reasoner(places, client)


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
            if self.reasoner.client is None:
                self.get_logger().warn(
                    "REASONER_ENDPOINT unset; suggestions will be wait")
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
