"""Cosmos3-Edge reasoner interface stub.

Input: camera frame + mission context.
Output: goal suggestion (named place / wait / ask human) only.
Never publishes velocity. TODO Embedl runtime wiring.
"""


class Reasoner:
    def suggest_goal(self, frame, context: dict) -> dict:
        return {"action": "wait", "reason": "stub, not wired"}


def main():
    raise SystemExit("stub: reasoner runtime not wired yet")
