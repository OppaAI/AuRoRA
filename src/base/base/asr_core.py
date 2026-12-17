"""ASR pure core: energy VAD segmentation + voice command mapping.

Stack mirrors Aiko-chan (sensory/listen.py): SenseVoice via
sherpa-onnx (int8 ONNX, OfflineRecognizer.from_sense_voice,
language auto, 2 CPU threads), dual VAD — energy gate plus Silero.
Energy thresholds reuse Aiko's vad.js values: start RMS 0.008,
end RMS 0.005. Silero confirm lives in asr_node (optional).
"""
import json
import math
import os
import re
from collections import deque
from dataclasses import dataclass, field

SAMPLE_RATE = 16000
FRAME_S = 0.03                      # 30 ms frames
START_RMS = 0.008                   # Aiko vad.js ENERGY_START_RMS
END_RMS = 0.005                     # Aiko vad.js ENERGY_END_RMS


def mic_gain(env=None):
    """MIC_GAIN env -> float, default 1.0. Invalid/non-positive -> 1.0,
    clamped to 64 so a typo cannot blow up VAD/ASR. His USB PnP mic
    (plughw:1,0) is very soft even at Mic 100%: start at 8."""
    env = os.environ if env is None else env
    try:
        gain = float(env.get("MIC_GAIN", "1.0"))
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(gain) or gain <= 0:
        return 1.0
    return min(gain, 64.0)


def apply_gain(samples, gain):
    """Float samples (-1..1) * gain, hard-clipped to int16 range."""
    if gain == 1.0:
        return list(samples)
    return [max(-1.0, min(32767 / 32768, s * gain)) for s in samples]


def gain_int16(samples, gain):
    """Int16 samples * gain, hard-clipped to [-32768, 32767]."""
    if gain == 1.0:
        return list(samples)
    return [max(-32768, min(32767, int(round(s * gain))))
            for s in samples]


def frame_rms(samples):
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


@dataclass
class VadSegmenter:
    """Feed float frames (-1..1); returns utterance samples or None.

    Speech starts after min_speech_frames above start_rms, ends after
    hangover_frames below end_rms, hard-capped at max_s. Pre-roll
    frames before the trigger are kept so word starts survive.
    """
    start_rms: float = START_RMS
    end_rms: float = END_RMS
    min_speech_frames: int = 3
    hangover_frames: int = 17       # ~0.5 s silence ends utterance
    max_s: float = 15.0
    pre_roll_frames: int = 5
    _pre: deque = field(default_factory=lambda: deque(maxlen=5))
    _buf: list = field(default_factory=list)
    _loud: int = 0
    _quiet: int = 0
    speaking: bool = False

    def __post_init__(self):
        self._pre = deque(maxlen=self.pre_roll_frames)

    def reset(self):
        self._pre.clear()
        self._buf, self._loud, self._quiet = [], 0, 0
        self.speaking = False

    def feed(self, samples):
        """One frame of float samples -> utterance list | None."""
        rms = frame_rms(samples)
        if not self.speaking:
            self._pre.append(list(samples))
            self._loud = self._loud + 1 if rms >= self.start_rms else 0
            if self._loud >= self.min_speech_frames:
                self.speaking, self._quiet = True, 0
                self._buf = [s for f in self._pre for s in f]
                self._pre.clear()
            return None
        self._buf.extend(samples)
        self._quiet = self._quiet + 1 if rms < self.end_rms else 0
        too_long = len(self._buf) >= self.max_s * SAMPLE_RATE
        if self._quiet >= self.hangover_frames or too_long:
            utterance, self._buf = self._buf, []
            self.speaking, self._loud, self._quiet = False, 0, 0
            return utterance
        return None

    def feed_rms(self, rms, frame_len=480):
        """Synthetic frame at a given RMS (tests / level meters)."""
        return self.feed([rms] * frame_len)


# Heard text -> actions on existing topics only. Chinese/Japanese
# variants: SenseVoice is multilingual, but these are UNVERIFIED
# until hwtest step 4 passes with them on the Jetson.
COMMANDS = [
    (("come here", "find me", "come to me", "过来", "来这里",
      "こっちに来て", "来て"),
     [{"topic": "find_master", "type": "bool", "value": True}]),
    (("stop", "cancel", "停", "停下", "止まって", "やめて"),
     [{"topic": "find_master", "type": "bool", "value": False}]),
    (("look around", "look around the room", "看看周围", "四处看看",
      "周りを見て"),
     [{"topic": "look_around", "type": "bool", "value": True}]),
    (("describe me", "what am i wearing", "描述我", "我穿了什么",
      "私を説明して", "何を着てる"),
     [{"topic": "look_around", "type": "bool", "value": True},
      {"topic": "reasoner_context", "type": "describe"}]),
]


def normalize(text):
    text = str(text or "").lower().strip()
    text = re.sub(r"[.!?。！？,，、'\"“”]", " ", text)
    return " ".join(text.split())


def map_command(text):
    """Heard text -> list of action dicts ([] = no command).

    Stop wins over everything if present, so "stop, don't come here"
    can never start the mission.
    """
    norm = normalize(text)
    if not norm:
        return []
    ordered = [COMMANDS[1]] + [c for c in COMMANDS if c is not COMMANDS[1]]
    for phrases, actions in ordered:
        for phrase in phrases:
            if phrase in norm:
                return [dict(a) for a in actions]
    return []


def heard_json(text, language=None, confidence=None):
    payload = {"text": str(text or "").strip()}
    if language:
        payload["language"] = language
    if confidence is not None:
        payload["confidence"] = confidence
    return json.dumps(payload, ensure_ascii=False)


def parse_heard(data):
    """heard topic payload (JSON or plain text) -> text."""
    try:
        obj = json.loads(data)
        if isinstance(obj, dict):
            return str(obj.get("text", "")).strip()
    except (ValueError, TypeError):
        pass
    return str(data or "").strip()
