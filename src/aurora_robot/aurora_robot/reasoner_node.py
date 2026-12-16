"""Cosmos3-Edge reasoner (Embedl, 88 tok/s Orin Nano measured).
TODO wire Embedl runtime endpoint; config in share/aurora_robot/config/reasoner.yaml.
Suggests goals only, never publishes velocity."""
from .reasoner_core import build_prompt, validate_suggestion
class Reasoner:
    def __init__(self, places, client=None):
        self.places=places; self.client=client
    def suggest_goal(self, frame, context):
        if self.client is None:
            return {"action":"wait","place":None,"reason":"reasoner runtime not wired"}
        raw=self.client(frame, build_prompt(context))
        return validate_suggestion(raw, self.places)
def main(): raise SystemExit("stub: Embedl runtime wiring pending hardware")
