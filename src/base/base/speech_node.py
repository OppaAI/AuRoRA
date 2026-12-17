"""say (std_msgs/String) -> Fish API TTS, Piper offline fallback.

Env: FISH_API_KEY (secret, env only), FISH_MODEL, FISH_VOICE_ID,
PIPER_BIN (default piper), PIPER_MODEL (.onnx path),
AUDIO_PLAYER (default aplay; paplay works too).
One utterance at a time from a queue; node never crashes on TTS errors.
Publishes speaking (Bool) so asr_node mutes itself while talking.
"""
import logging, os, queue, shutil, subprocess, tempfile, threading
import json as _json
import urllib.request

from .speech_core import FISH_URL, clean_text, fish_headers, fish_payload, speak

log = logging.getLogger("aurora.speech")


def _play_wav(path):
    player = os.environ.get("AUDIO_PLAYER", "aplay")
    if not shutil.which(player):
        log.warning("audio player %s not found", player)
        return False
    return subprocess.run([player, path], capture_output=True,
                          timeout=60).returncode == 0


def fish_say(text, opener=None):
    key = (os.environ.get("FISH_API_KEY") or "").strip()
    if not key:
        return False
    req = urllib.request.Request(
        FISH_URL,
        data=_json.dumps(fish_payload(
            text, os.environ.get("FISH_VOICE_ID") or None)).encode(),
        headers=fish_headers(key, os.environ.get("FISH_MODEL")),
        method="POST")
    open_fn = opener or (lambda r: urllib.request.urlopen(r, timeout=30))
    audio = open_fn(req).read()
    if not audio:
        return False
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(audio)
        path = f.name
    try:
        return _play_wav(path)
    finally:
        os.unlink(path)


def piper_say(text):
    piper = os.environ.get("PIPER_BIN", "piper")
    model = os.environ.get("PIPER_MODEL", "")
    if not shutil.which(piper) or not model:
        log.warning("piper unavailable (bin=%s model set=%s)", piper, bool(model))
        return False
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        path = f.name
    try:
        # subprocess.run waits: synthesis fully finishes (and the wav
        # is verified non-trivial) before playback starts.
        r = subprocess.run([piper, "--model", model, "--output_file", path],
                           input=text.encode(), capture_output=True, timeout=60)
        ok = (r.returncode == 0 and os.path.exists(path)
              and os.path.getsize(path) > 1000)
        return ok and _play_wav(path)
    finally:
        if os.path.exists(path):
            os.unlink(path)


class Speaker:
    """Non-blocking queue, one utterance at a time."""

    def __init__(self, fish_fn=fish_say, piper_fn=piper_say,
                 on_speaking=None):
        self.q = queue.Queue(maxsize=20)
        self.fish_fn, self.piper_fn = fish_fn, piper_fn
        self.on_speaking = on_speaking or (lambda speaking: None)
        threading.Thread(target=self._loop, daemon=True).start()

    def say(self, text):
        text = clean_text(text)
        if text:
            try:
                self.q.put_nowait(text)
            except queue.Full:
                log.warning("speech queue full, dropping: %s", text[:40])

    def _loop(self):
        while True:
            text = self.q.get()
            self.on_speaking(True)
            try:
                used = speak(text, os.environ, self.fish_fn, self.piper_fn,
                             piper_available=bool(
                                 shutil.which(os.environ.get("PIPER_BIN", "piper"))))
                if used is None:
                    log.warning("no speech backend could say: %s", text[:60])
            except Exception:
                log.exception("speech failed")
            finally:
                if self.q.empty():
                    self.on_speaking(False)


try:
    import rclpy
    from rclpy.node import Node
    from std_msgs.msg import Bool, String
except ImportError:
    rclpy = None

if rclpy:
    class SpeechNode(Node):
        def __init__(self):
            super().__init__("speech_node")
            self.pub_speaking = self.create_publisher(Bool, "speaking", 10)
            self.speaker = Speaker(on_speaking=lambda speaking:
                                   self.pub_speaking.publish(
                                       Bool(data=bool(speaking))))
            self.create_subscription(String, "say", self.on_say, 10)
            fish = "set" if os.environ.get("FISH_API_KEY") else \
                "not set, piper only"
            self.get_logger().info(f"speech ready (fish key {fish})")

        def on_say(self, msg):
            self.speaker.say(msg.data)


def main():
    rclpy.init()
    rclpy.spin(SpeechNode())
    rclpy.shutdown()
