"""Mic -> energy VAD (+ optional Silero) -> SenseVoice -> heard.

Same stack as Aiko-chan sensory/listen.py: sherpa-onnx
OfflineRecognizer.from_sense_voice, int8 model, language auto
(ASR_LANGUAGE), 2 CPU threads (ASR_NUM_THREADS), cpu provider.
Self-configuring: no env needed normally. Model auto-discovered
(AuRoRA/models, ~/models, Aiko HF cache ~/.cache/huggingface,
~/Aiko-chan — model.int8.onnx with tokens.txt beside it, reused
read-only, nothing downloaded/copied); sherpa-onnx imported from
system python, else AuRoRA .venv, else Aiko venv site-packages.
Env overrides win when set:

  SENSEVOICE_MODEL   path to model.int8.onnx (override)
  SENSEVOICE_TOKENS  path to tokens.txt (default: beside model)
  SILERO_VAD_MODEL   optional silero_vad.onnx; when set and
                     sherpa-onnx VAD loads, segments must also pass
                     Silero (Aiko dual-VAD policy). Energy-only
                     otherwise, logged.
  MIC_DEVICE         arecord device (default "default") or
                     sounddevice index/name if MIC_BACKEND=sounddevice
  MIC_BACKEND        arecord (default) | sounddevice
  MIC_GAIN           software gain before VAD+SenseVoice, float,
                     default 1.0, clipped. Soft USB PnP mic on
                     plughw:1,0: try MIC_GAIN=8

Publishes heard (JSON {text, language?}) + heard_text (plain).
Voice commands publish on existing topics: find_master,
look_around, reasoner_context (describe). Muted while `speaking`
is true so the robot never hears itself. Missing model/runtime/mic
logs a clear warning and the node idles — launch never crashes.
"""
import json
import logging
import os
import struct
import subprocess
import threading

from .asr_core import (SAMPLE_RATE, VadSegmenter, apply_gain,
                       asr_missing_pieces, find_sensevoice_model,
                       heard_json, import_sherpa, map_command,
                       mic_gain)
from .find_master_core import describe_context

log = logging.getLogger("aurora.asr")
FRAME_SAMPLES = int(SAMPLE_RATE * 0.03)


def load_recognizer(env=None):
    """SenseVoice recognizer or (None, exact_reason). Never raises.
    No env needed: model auto-discovered (Aiko HF cache reused),
    sherpa-onnx from system/AuRoRA .venv/Aiko venv. Env wins."""
    env = os.environ if env is None else env
    missing, info = asr_missing_pieces(env)
    if missing:
        return None, "; ".join(missing)
    model, tokens = info["model"], info["tokens"]
    sherpa_onnx, source = import_sherpa(env)
    log.info("ASR model %s (tokens %s), sherpa_onnx from %s",
             model, tokens, source)
    try:
        rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=model, tokens=tokens,
            language=env.get("ASR_LANGUAGE", "auto"),
            num_threads=int(env.get("ASR_NUM_THREADS", "2")),
            provider=env.get("ASR_DEVICE", "cpu"))
        return rec, "ok"
    except Exception as e:  # bad model, arch mismatch, ...
        return None, f"sensevoice load failed: {e}"


def transcribe(recognizer, samples):
    stream = recognizer.create_stream()
    stream.accept_waveform(SAMPLE_RATE, samples)
    recognizer.decode_stream(stream)
    result = stream.result
    text = (getattr(result, "text", "") or "").strip()
    lang = getattr(result, "lang", None) or None
    return text, lang


def silero_confirms(samples, env=None):
    """Optional Silero gate. True when unset/unavailable (energy
    already passed); False only on a clear Silero rejection."""
    env = os.environ if env is None else env
    model = (env.get("SILERO_VAD_MODEL") or "").strip()
    if not model or not os.path.exists(model):
        return True
    try:
        sherpa_onnx, _ = import_sherpa(env)
        if sherpa_onnx is None:
            return True
        cfg = sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model = model
        cfg.sample_rate = SAMPLE_RATE
        vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)
        vad.accept_waveform(samples)
        vad.flush()
        return not vad.empty()
    except Exception as e:
        log.warning("silero vad unavailable (%s), energy only", e)
        return True


class MicCapture:
    """16 kHz mono float frames from arecord or sounddevice."""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.backend = env.get("MIC_BACKEND", "arecord")
        self.device = env.get("MIC_DEVICE", "default")
        self.gain = mic_gain(env)
        self._proc = None
        self._stream = None
        self._queue = None

    def start(self):
        if self.backend == "sounddevice":
            import queue

            import sounddevice as sd
            self._queue = queue.Queue()
            device = int(self.device) if str(self.device).isdigit() \
                else (None if self.device == "default" else self.device)
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                blocksize=FRAME_SAMPLES, device=device,
                callback=lambda indata, *_: self._queue.put(
                    apply_gain([float(s) for s in indata[:, 0]],
                               self.gain)))
            self._stream.start()
        else:
            self._proc = subprocess.Popen(
                ["arecord", "-q", "-D", self.device, "-f", "S16_LE",
                 "-r", str(SAMPLE_RATE), "-c", "1", "-t", "raw"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return self

    def read_frame(self):
        """One 30 ms frame of floats, or None when mic is gone."""
        if self._queue is not None:
            try:
                return self._queue.get(timeout=5)
            except Exception:
                return None
        raw = self._proc.stdout.read(FRAME_SAMPLES * 2)
        if len(raw) < FRAME_SAMPLES * 2:
            return None
        ints = struct.unpack(f"<{FRAME_SAMPLES}h", raw)
        return apply_gain([s / 32768.0 for s in ints], self.gain)

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
        if self._proc is not None:
            self._proc.terminate()


try:
    import rclpy
    from rclpy.node import Node
    from std_msgs.msg import Bool, String
except ImportError:
    rclpy = None

if rclpy:
    class AsrNode(Node):
        def __init__(self):
            super().__init__("asr_node")
            self.pub_heard = self.create_publisher(String, "heard", 10)
            self.pub_text = self.create_publisher(String, "heard_text", 10)
            self.pub_find = self.create_publisher(Bool, "find_master", 10)
            self.pub_look = self.create_publisher(Bool, "look_around", 10)
            self.pub_ctx = self.create_publisher(
                String, "reasoner_context", 10)
            self.speaking = False
            self.create_subscription(Bool, "speaking", self.on_speaking, 10)
            self.recognizer, why = load_recognizer()
            if self.recognizer is None:
                self.get_logger().warning(
                    f"ASR idle: {why}. Node stays up; see README ASR setup.")
                return
            silero = " + Silero" if os.environ.get(
                "SILERO_VAD_MODEL") else ""
            model, _tok, _roots = find_sensevoice_model()
            self.get_logger().info(
                f"ASR ready (SenseVoice {model}, energy VAD{silero}, "
                f"mic {os.environ.get('MIC_DEVICE', 'default')} "
                f"gain {mic_gain()})")
            threading.Thread(target=self._listen, daemon=True).start()

        def on_speaking(self, msg):
            self.speaking = bool(msg.data)

        def _listen(self):
            vad = VadSegmenter()
            try:
                mic = MicCapture().start()
            except Exception as e:
                self.get_logger().warning(f"ASR idle: mic failed: {e}")
                return
            while rclpy.ok():
                frame = mic.read_frame()
                if frame is None:
                    self.get_logger().warning("ASR mic stream ended")
                    return
                if self.speaking:      # never hear ourselves
                    vad.reset()
                    continue
                utterance = vad.feed(frame)
                if utterance:
                    self._on_utterance(utterance)

        def _on_utterance(self, samples):
            if not silero_confirms(samples):
                return
            try:
                text, lang = transcribe(self.recognizer, samples)
            except Exception:
                self.get_logger().exception("transcribe failed")
                return
            if not text:
                return
            self.get_logger().info(f"heard: {text}")
            self.pub_heard.publish(String(data=heard_json(text, lang)))
            self.pub_text.publish(String(data=text))
            for action in map_command(text):
                if action["topic"] == "find_master":
                    self.pub_find.publish(Bool(data=action["value"]))
                elif action["topic"] == "look_around":
                    self.pub_look.publish(Bool(data=True))
                elif action["type"] == "describe":
                    self.pub_ctx.publish(String(
                        data=json.dumps(describe_context())))


def main():
    if rclpy is None:
        raise SystemExit("rclpy required (ROS 2 Jazzy)")
    rclpy.init()
    rclpy.spin(AsrNode())
    rclpy.shutdown()
