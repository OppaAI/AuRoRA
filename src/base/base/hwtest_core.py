"""Hardware acceptance test: step list + result recording. Pure.

hwtest.py runs the actions on the Jetson; this module only knows
the steps, how to parse pass/fail/skip, and how to render the
report he pastes back.
"""
from dataclasses import dataclass, field

# (id, title, what happens, safety warning or "")
STEPS = [
    ("tts_piper", "Speaker / TTS (Piper, offline)",
     "Robot speaks a phrase with Piper, no network.", ""),
    ("tts_fish", "TTS (Fish API)",
     "Robot speaks a phrase via Fish API. Skipped if no FISH_API_KEY.",
     ""),
    ("mic", "Microphone record + playback",
     "Records 3 s from the mic, plays it back through the speaker.", ""),
    ("asr", "VAD + ASR (SenseVoice)",
     "You say a phrase; heard text is shown for you to confirm.", ""),
    ("pantilt", "Pan-tilt + look-around sweep",
     "Camera centres, looks left/right/up/down, then sweeps.",
     "Keep cables clear of the moving camera head."),
    ("controller", "PS3 controller indices",
     "Live /joy axes+buttons shown; press L2, right stick, R3.",
     ""),
    ("motors_bench", "Motors bench (wheels off ground)",
     "Bench sequence: stop, left, right, both, reverse, stop.",
     "ROBOT RAISED, tracks off ground, power switch reachable."),
    ("teleop", "Teleop floor drive + deadman",
     "Short drive with L2 + left stick; releasing L2 must stop it.",
     "Clear floor, slow, stay ready to grab the robot / cut power."),
    ("lidar", "LiDAR wall stop",
     "Nearest obstacle shown; drive slowly at a wall, must stop "
     "before 0.30 m.",
     "Slow only, supervised, hand ready. Do not ram the wall."),
    ("oakd", "OAK-D color + depth + cliff",
     "Boot status, color/depth topics, cliff flag checked; "
     "stand in front, then near a drop edge.",
     ""),
    ("reasoner", "Cosmos / reasoner describe",
     "Describe request sent; reply shown. Skipped if no endpoint.",
     ""),
    ("find_master", "Find-master full sequence",
     "Robot searches, approaches you, stops ~1 m, sweeps, "
     "describes you out loud.",
     "Supervised, clear floor, ready to say stop / cut power."),
    ("cam_cosmos", "Camera feed + Cosmos readout (loop)",
     "Grabs /camera_frame, saves the latest frame to "
     "/tmp/camcosmos-latest.jpg, asks Cosmos to describe it; "
     "repeats for CAMCOSMOS_SECONDS (default 60 s).",
     "Camera + robot live; keep people aware they are seen/heard."),
]
STEP_IDS = [s[0] for s in STEPS]

RESULTS = {"p": "pass", "pass": "pass", "f": "fail", "fail": "fail",
           "s": "skip", "skip": "skip"}


def parse_result(text):
    """'p'/'f'/'s' (or full word) -> pass|fail|skip, else None."""
    return RESULTS.get(str(text or "").strip().lower())


@dataclass
class HwTestReport:
    date: str = ""
    results: dict = field(default_factory=dict)   # id -> (result, note)

    def record(self, step_id, result, note=""):
        if step_id not in STEP_IDS:
            raise ValueError(f"unknown step {step_id}")
        if result not in ("pass", "fail", "skip"):
            raise ValueError(f"bad result {result}")
        self.results[step_id] = (result, str(note or "").strip())

    def summary(self):
        counts = {"pass": 0, "fail": 0, "skip": 0, "not_run": 0}
        for step_id in STEP_IDS:
            counts[self.results.get(step_id, ("not_run",))[0]] += 1
        return counts

    def render(self):
        c = self.summary()
        lines = [f"# AuRoRA hardware test — {self.date}", "",
                 f"pass {c['pass']} / fail {c['fail']} / "
                 f"skip {c['skip']} / not run {c['not_run']}", "",
                 "| # | Step | Result | Note |",
                 "|---|------|--------|------|"]
        for i, (step_id, title, _what, _warn) in enumerate(STEPS, 1):
            result, note = self.results.get(step_id, ("not run", ""))
            note = note.replace("|", "/").replace("\n", " ")
            lines.append(f"| {i} | {title} | {result} | {note} |")
        return "\n".join(lines) + "\n"
