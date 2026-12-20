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

_PIPER_BIN_CANDIDATES = (
    "~/.local/bin/piper",
    "~/AuRoRA/.venv/bin/piper",
    "~/AGi-dev/eric/.venv/bin/piper",
)
_PIPER_MODEL_CANDIDATES = (
    "~/voices/en_US-lessac-medium.onnx",
    "~/voices/*.onnx",
    "~/models/*.onnx",
    "~/.agi/voices/*.onnx",
)


def find_piper_bin():
    """Piper binary: $PIPER_BIN, PATH, then known venv/locations."""
    env = (os.environ.get("PIPER_BIN") or "").strip()
    if env:
        if shutil.which(env) or os.path.isfile(env):
            return env
    found = shutil.which("piper")
    if found:
        return found
    for raw in _PIPER_BIN_CANDIDATES:
        path = os.path.expanduser(raw)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def find_piper_model():
    """Piper voice: $PIPER_MODEL, then known Jetson locations."""
    import glob as _glob
    env = (os.environ.get("PIPER_MODEL") or "").strip()
    if env and os.path.isfile(os.path.expanduser(env)):
        return os.path.expanduser(env)
    for raw in _PIPER_MODEL_CANDIDATES:
        for path in sorted(_glob.glob(os.path.expanduser(raw))):
            if os.path.isfile(path):
                return path
    return None


def _play_wav(path):
    player = os.environ.get("AUDIO_PLAYER", "aplay")
    if not shutil.which(player):
        log.warning("audio player %s not found", player)
        return False
    return subprocess.run([player, path], capture_output=True,
                          timeout=60).returncode == 0


def _synthesize_fish(text, opener=None):
    """Fish TTS -> wav path (caller plays + deletes), or None."""
    key = (os.environ.get("FISH_API_KEY") or "").strip()
    if not key:
        return None
    req = urllib.request.Request(
        FISH_URL,
        data=_json.dumps(fish_payload(
            text, os.environ.get("FISH_VOICE_ID") or None)).encode(),
        headers=fish_headers(key, os.environ.get("FISH_MODEL")),
        method="POST")
    open_fn = opener or (lambda r: urllib.request.urlopen(r, timeout=30))
    audio = open_fn(req).read()
    if not audio:
        return None
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(audio)
        return f.name


def fish_say(text, opener=None):
    path = _synthesize_fish(text, opener)
    if not path:
        return False
    try:
        return _play_wav(path)
    finally:
        os.unlink(path)


def _synthesize_piper(text):
    """Piper TTS -> wav path (caller plays + deletes), or None."""
    piper = find_piper_bin()
    model = find_piper_model()
    if not piper or not model:
        log.warning("piper unavailable (bin=%s model=%s)", piper, model)
        return None
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        path = f.name
    # subprocess.run waits: synthesis fully finishes (and the wav
    # is verified non-trivial) before playback starts.
    try:
        r = subprocess.run([piper, "--model", model, "--output_file", path],
                           input=text.encode(), capture_output=True, timeout=60)
        ok = (r.returncode == 0 and os.path.exists(path)
              and os.path.getsize(path) > 1000)
        return path if ok else None
    except Exception:
        return None


def piper_say(text):
    path = _synthesize_piper(text)
    if not path:
        return False
    try:
        return _play_wav(path)
    finally:
        if os.path.exists(path):
            os.unlink(path)


def _wav_rms_envelope(path, hop_s=0.05):
    """RMS (0..1) of a 16-bit PCM wav, one value per hop window.

    Pure-stdlib (wave + struct); non-PCM wavs yield an empty list.
    """
    import struct
    import wave
    out = []
    try:
        with wave.open(path, "rb") as wf:
            if wf.getsampwidth() != 2:
                return out
            frames = wf.getnframes()
            rate = wf.getframerate()
            hop = max(1, int(rate * hop_s))
            total = frames
            pos = 0
            buf = 4096
            acc = []
            while pos < total:
                n = min(buf, total - pos)
                raw = wf.readframes(n)
                pos += n
                acc.extend(struct.unpack("<%dh" % (len(raw) // 2), raw))
                if len(acc) >= hop:
                    chunk = acc[:hop]
                    del acc[:hop]
                    rms = ((sum(v * v for v in chunk) / len(chunk)) ** 0.5
                           / 32768.0)
                    out.append(min(1.0, rms))
            if acc:
                rms = ((sum(v * v for v in acc) / len(acc)) ** 0.5 / 32768.0)
                out.append(min(1.0, rms))
    except Exception:
        return out
    return out


class Speaker:
    """Non-blocking queue, one utterance at a time."""

    def __init__(self, fish_fn=fish_say, piper_fn=piper_say,
                 on_speaking=None, on_audio_rms=None):
        self.q = queue.Queue(maxsize=20)
        self.fish_fn, self.piper_fn = fish_fn, piper_fn
        self.on_speaking = on_speaking or (lambda speaking: None)
        self.on_audio_rms = on_audio_rms or (lambda rms: None)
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
                                 find_piper_bin() and find_piper_model()))
                if used is None:
                    log.warning("no speech backend could say: %s", text[:60])
            except Exception:
                log.exception("speech failed")
            finally:
                if self.q.empty():
                    self.on_speaking(False)

    def play_wav_with_rms(self, path):
        """Play a wav while publishing its RMS envelope (~20 Hz).

        The envelope thread walks the pre-computed RMS timeline and
        sleeps one hop between values, so it stays roughly in sync
        with playback without measuring real audio output.
        """
        envelope = _wav_rms_envelope(path)
        stop = threading.Event()

        def publish():
            for value in envelope:
                if stop.is_set():
                    return
                self.on_audio_rms(value)
                stop.wait(0.05)

        worker = threading.Thread(target=publish, daemon=True)
        worker.start()
        try:
            ok = _play_wav(path)
        finally:
            stop.set()
            self.on_audio_rms(0.0)
        return ok


try:
    import rclpy
    from rclpy.node import Node
    from std_msgs.msg import Bool, Float32, String
except ImportError:
    rclpy = None

if rclpy:
    def _fish_with_rms(speaker):
        def fn(text):
            path = _synthesize_fish(text)
            if not path:
                return False
            try:
                return speaker.play_wav_with_rms(path)
            finally:
                os.unlink(path)
        return fn

    def _piper_with_rms(speaker):
        def fn(text):
            path = _synthesize_piper(text)
            if not path:
                return False
            try:
                return speaker.play_wav_with_rms(path)
            finally:
                os.unlink(path)
        return fn

    class SpeechNode(Node):
        def __init__(self):
            super().__init__("speech_node")
            self.pub_speaking = self.create_publisher(Bool, "speaking", 10)
            self.pub_rms = self.create_publisher(Float32, "audio_rms", 10)
            self.speaker = Speaker(
                on_speaking=lambda speaking:
                self.pub_speaking.publish(Bool(data=bool(speaking))),
                on_audio_rms=lambda rms: self.pub_rms.publish(
                    Float32(data=float(rms))))
            self.speaker.fish_fn = _fish_with_rms(self.speaker)
            self.speaker.piper_fn = _piper_with_rms(self.speaker)
            self.create_subscription(String, "say", self.on_say, 10)
            fish = "set" if os.environ.get("FISH_API_KEY") else \
                "not set, piper only"
            self.get_logger().info(
                f"speech ready (fish key {fish}, piper bin="
                f"{find_piper_bin()}, model={find_piper_model()})")

        def on_say(self, msg):
            self.speaker.say(msg.data)


def main():
    rclpy.init()
    rclpy.spin(SpeechNode())
    rclpy.shutdown()
