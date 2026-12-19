"""Interactive hardware acceptance test — run ON the Jetson.

    ros2 run base hwtest        (or: python -m base.hwtest)

Numbered steps: explains, warns, waits for your Enter, runs the
action, asks pass/fail/skip + optional note. Nothing drives
without explicit per-step confirmation. Ctrl-C stops the robot
(zero cmd_vel_raw + find_master false) and still saves the report
hwtest-report-<date>.md in the current directory — paste it back.

Assumes base.launch.py (+ teleop.launch.py for drive steps) is
already running in other terminals where a step needs it; steps
say so and skip gracefully when topics/tools are missing.
"""
import datetime
import os
import shutil
import struct
import subprocess
import sys
import time
import wave

from .hwtest_core import STEPS, HwTestReport, parse_result


class SkipStep(Exception):
    pass


def sh(cmd, timeout=30):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)


def ros2_pub(topic, msg_type, data, timeout=15):
    if not shutil.which("ros2"):
        raise SkipStep("ros2 not on PATH (source install/setup.bash?)")
    r = sh(["ros2", "topic", "pub", "--once", topic, msg_type, data],
           timeout=timeout)
    if r.returncode != 0:
        raise SkipStep(f"publish {topic} failed: {r.stderr.strip()[:200]}")


def ros2_echo_once(topic, timeout=10):
    if not shutil.which("ros2"):
        raise SkipStep("ros2 not on PATH")
    try:
        r = sh(["ros2", "topic", "echo", "--once", topic], timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SkipStep(f"no message on {topic} in {timeout}s "
                       "(driver/node running?)")
    if r.returncode != 0 or not r.stdout.strip():
        raise SkipStep(f"nothing on {topic}: {r.stderr.strip()[:200]}")
    return r.stdout.strip()


def ros2_topics():
    if not shutil.which("ros2"):
        return []
    try:
        return sh(["ros2", "topic", "list"], timeout=15).stdout.split()
    except subprocess.TimeoutExpired:
        return []


def emergency_stop():
    """Best effort: zero velocity + cancel mission. Never raises."""
    if not shutil.which("ros2"):
        return
    for topic, typ, data in [
            ("/cmd_vel_raw", "geometry_msgs/msg/Twist", "{}"),
            ("/find_master", "std_msgs/msg/Bool", "{data: false}")]:
        try:
            sh(["ros2", "topic", "pub", "--once", topic, typ, data],
               timeout=8)
        except Exception:
            pass


# --- step actions: return detail string, raise SkipStep to skip ---

def step_tts_piper():
    from .speech_node import piper_say
    if not piper_say("Hardware test. Piper speaking, master."):
        raise SkipStep("Piper failed — check PIPER_BIN/PIPER_MODEL/"
                       "AUDIO_PLAYER and speaker device")
    return "phrase played via Piper"


def step_tts_fish():
    if not (os.environ.get("FISH_API_KEY") or "").strip():
        raise SkipStep("FISH_API_KEY not set")
    from .speech_node import fish_say
    if not fish_say("Hardware test. Fish speaking, master."):
        raise SkipStep("Fish API/playback failed (network, key, player)")
    return "phrase played via Fish"


def gain_wav(path, gain, out_path=None):
    """Rewrite s16 wav with MIC_GAIN applied (clipped), stdlib only.
    Returns path to play (original when gain == 1.0)."""
    if gain == 1.0:
        return path
    from .asr_core import gain_int16
    out_path = out_path or path.replace(".wav", "-gain.wav")
    with wave.open(path, "rb") as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    ints = struct.unpack(f"<{len(frames) // 2}h", frames)
    gained = struct.pack(f"<{len(ints)}h", *gain_int16(ints, gain))
    with wave.open(out_path, "wb") as w:
        w.setparams(params)
        w.writeframes(gained)
    return out_path


def step_mic(runner=None, sleep=None, path="/tmp/aurora-hwtest-mic.wav"):
    """Record fully, verify, pause, then play. Strictly sequential:
    subprocess.run waits, and a stale wav from an earlier run is
    deleted first so playback can never precede/fake recording."""
    runner = runner or sh
    sleep = sleep or time.sleep
    if not shutil.which("arecord"):
        raise SkipStep("arecord not found")
    device = os.environ.get("MIC_DEVICE", "default")
    if os.path.exists(path):
        os.unlink(path)
    print("Recording starts in 1 s — get ready...", flush=True)
    sleep(1)
    print("Recording 3 s — say something now...", flush=True)
    r = runner(["arecord", "-q", "-D", device, "-f", "S16_LE", "-r",
                "16000", "-c", "1", "-d", "3", path], timeout=15)
    if r.returncode != 0:
        raise SkipStep(f"arecord failed: {r.stderr.strip()[:200]}")
    size = os.path.getsize(path) if os.path.exists(path) else 0
    # 3 s of 16 kHz mono s16 = 96,000 bytes + wav header.
    if size < 8000:
        raise SkipStep(f"recording too small ({size} bytes) — "
                       "mic device/gain? not playing it back")
    from .asr_core import mic_gain
    gain = mic_gain()
    play_path = gain_wav(path, gain)
    print(f"Recorded {size} bytes. Playing it back"
          f"{f' with MIC_GAIN={gain:g}' if gain != 1.0 else ''}...",
          flush=True)
    sleep(0.5)
    player = os.environ.get("AUDIO_PLAYER", "aplay")
    r = runner([player, play_path], timeout=15)
    if r.returncode != 0:
        raise SkipStep(f"playback failed: {r.stderr.strip()[:200]}")
    return (f"recorded {size} bytes, then played via {device}"
            f" (MIC_GAIN={gain:g})")


def step_asr():
    # Exact diagnosis first, no generic "not setup": model
    # (auto-discovered incl. Aiko HF cache), sherpa-onnx
    # (system/AuRoRA .venv/Aiko venv), mic device.
    from .asr_core import asr_missing_pieces, mic_gain
    missing, info = asr_missing_pieces()
    if not shutil.which("arecord"):
        missing.append("mic: arecord not found (alsa-utils)")
    else:
        device = os.environ.get("MIC_DEVICE", "default")
        try:
            r = sh(["arecord", "-l"], timeout=10)
            if "card " not in (r.stdout + r.stderr):
                missing.append(
                    f"mic: no capture card in arecord -l "
                    f"(MIC_DEVICE={device}) — mic plugged in?")
            else:
                info["mic"] = device
        except Exception as e:
            missing.append(f"mic: arecord -l failed: {e}")
    if missing:
        raise SkipStep("ASR not ready — " + "; ".join(missing))
    print(f"ASR model {info['model']}")
    print(f"sherpa_onnx from {info['sherpa']}, "
          f"mic {info.get('mic', 'default')} gain {mic_gain():g}")
    if "/heard_text" not in ros2_topics():
        raise SkipStep(
            "/heard_text missing — asr_node not running? "
            "base.launch.py up, same ROS domain? Model/sherpa/mic "
            "above are OK, so check launch log ASR line")
    print('Say: "come here"  (listening 15 s; robot may start '
          'find-master — say "stop" after, or it times out searching)')
    try:
        heard = ros2_echo_once("/heard_text", timeout=15)
    except SkipStep:
        raise SkipStep(
            "nothing heard in 15 s — model/sherpa/mic present "
            f"({info['model']}, mic {info.get('mic', 'default')} "
            f"gain {mic_gain():g}); speak louder/closer, check "
            "test 3 mic level, MIC_GAIN=8 for soft USB mic, "
            "launch log for 'ASR ready' vs 'ASR idle'")
    print(f"Heard: {heard}")
    return f"heard: {heard[:120]}"


def step_pantilt():
    for name, data, wait in [
            ("centre", "{x: 0.0, y: 0.0}", 1.5),
            ("left", "{x: -60.0, y: 0.0}", 1.5),
            ("right", "{x: 60.0, y: 0.0}", 1.5),
            ("up", "{x: 0.0, y: 45.0}", 1.5),
            ("down", "{x: 0.0, y: -45.0}", 1.5),
            ("centre", "{x: 0.0, y: 0.0}", 1.0)]:
        print(f"  pan-tilt {name}")
        ros2_pub("/pantilt_cmd", "geometry_msgs/msg/Vector3", data)
        time.sleep(wait)
    print("  look-around sweep")
    ros2_pub("/look_around", "std_msgs/msg/Bool", "{data: true}")
    time.sleep(8)
    return "centre/left/right/up/down + sweep sent"


def step_controller():
    print("Press L2, move right stick, press R3. Watching /joy 10 s...")
    try:
        r = sh(["ros2", "topic", "echo", "/joy"], timeout=10)
        out = r.stdout
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) \
            else (e.stdout or "")
    if not out.strip():
        raise SkipStep("no /joy messages — joy node running, PS3 paired?")
    print(out[-1500:])
    return "joy messages seen; indices noted by tester"


def step_motors_bench():
    from .bench import CHECKLIST, run
    from .motor_bridge import MotorLink
    for i, item in enumerate(CHECKLIST, 1):
        print(f"  {i}. [ ] {item}")
    if input("All checked, wheels off ground? type YES: ") != "YES":
        raise SkipStep("bench not confirmed")
    link = MotorLink()
    try:
        run(link, live=True)
    finally:
        link.stop()
    return "bench sequence sent live"


def step_teleop():
    print("Hold L2 + left stick: drive ~1 m, then RELEASE L2 — "
          "robot must stop. 20 s window.")
    time.sleep(20)
    emergency_stop()
    return "teleop window done, stop sent"


def step_lidar():
    topics = ros2_topics()
    missing = [t for t in ("/scan", "/lidar/status")
               if t not in topics]
    if missing:
        raise SkipStep(f"missing topics {missing} — lidar_node not "
                       "running (launch with lidar:=true)")
    status = ros2_echo_once("/lidar/status", timeout=10)
    print(f"lidar status: {status[:200]}")
    if "running" not in status:
        raise SkipStep("lidar not running — check port/baud in "
                       "config/lidar.yaml, ls -l /dev/ttyUSB* "
                       "/dev/serial/by-id/, dialout group, "
                       "lidar spinning; see README LiDAR")
    near = ros2_echo_once("/nearest_obstacle_m", timeout=10)
    print(f"nearest_obstacle_m: {near}")
    print("Now drive SLOWLY toward a wall (L2 + stick). Safety must "
          "stop the robot before 0.30 m. 25 s window.")
    time.sleep(25)
    emergency_stop()
    near = ros2_echo_once("/nearest_obstacle_m", timeout=10)
    print(f"nearest_obstacle_m after: {near}")
    return "wall approach done"


def step_oakd():
    topics = ros2_topics()
    missing = [t for t in ("/oak/color/image_raw",
                           "/oak/depth/image_raw", "/oak/status")
               if t not in topics]
    if missing:
        raise SkipStep(f"missing topics {missing} — oak_node not "
                       "running (launch with oak:=true)")
    status = ros2_echo_once("/oak/status", timeout=10)
    print(f"oak status: {status[:200]}")
    if "booted" not in status:
        raise SkipStep("OAK-D not booted — check USB3 link + udev "
                       "rules 03e7:2485/f63b, see README")
    print("Stand in front of the robot, then near a drop edge...")
    cliff = ros2_echo_once("/oak/cliff", timeout=10)
    print(f"cliff: {cliff[:200]} (publish-only, untuned)")
    return "color+depth+status live (YOLO .blob still TODO)"


def _echo_string_data(topic, timeout=15):
    """ros2_echo_once on a std_msgs/String topic -> bare payload text."""
    raw = ros2_echo_once(topic, timeout=timeout).strip()
    if raw.startswith("data:"):
        raw = raw[len("data:"):].strip()
    if len(raw) >= 2 and raw[0] in (chr(39), chr(34)) and raw[-1] == raw[0]:
        raw = raw[1:-1]
    return "".join(raw.split())


def _ask_reasoner(payload, timeout=60):
    """Publish a reasoner_context payload; return first suggestion echo.

    Echo starts FIRST and discovery settles before publishing: a cold
    `ros2 topic pub --once` can fire before Zenoh subscription matching
    completes and the message is silently lost (observed live twice).
    Publishing twice per attempt guards the same race on the pub side;
    a duplicate suggestion may arrive a round late, which is harmless
    for these describe prompts.
    """
    for _attempt in range(2):
        proc = subprocess.Popen(
            ["timeout", str(timeout), "ros2", "topic", "echo", "--once",
             "/reasoner_suggestion"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        time.sleep(3)
        ros2_pub("/reasoner_context", "std_msgs/msg/String", payload)
        ros2_pub("/reasoner_context", "std_msgs/msg/String", payload)
        try:
            out, _ = proc.communicate(timeout=timeout + 15)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
        if out and "data:" in out:
            return out
    raise SkipStep(f"no message on /reasoner_suggestion in {timeout}s "
                   "(driver/node running?)")


def step_reasoner():
    # No env gate: reasoner defaults to the Embedl socket and
    # base.launch.py autostarts Embedl (embedl:=false opts out).
    from .find_master_core import describe_context
    import json
    frame = None
    try:
        frame = _echo_string_data("/camera_frame", timeout=6) or None
    except SkipStep:
        pass
    payload = "{data: " + json.dumps(json.dumps(describe_context(frame=frame))) + "}"
    reply = _ask_reasoner(payload, timeout=60)
    if "not configured" in reply:
        raise SkipStep("reasoner not configured: " + reply[:200])
    print(reply[:2000])
    return "reasoner replied"

def step_cam_cosmos():
    """Loop: /camera_frame -> save jpg -> Cosmos describe -> print readout."""
    import base64
    import json
    from .find_master_core import describe_context, description_from_reply
    try:
        duration = int(os.environ.get("CAMCOSMOS_SECONDS", "60"))
    except ValueError:
        duration = 60
    duration = max(5, duration)
    latest = os.environ.get("CAMCOSMOS_FRAME", "/tmp/camcosmos-latest.jpg")
    deadline = time.time() + duration
    count = 0
    misses = 0
    while time.time() < deadline:
        try:
            frame = _echo_string_data("/camera_frame", timeout=10)
        except SkipStep as e:
            misses += 1
            print(f"  (no frame this round: {e})")
            time.sleep(2)
            continue
        if not frame:
            misses += 1
            print("  (empty frame this round)")
            time.sleep(2)
            continue
        try:
            with open(latest, "wb") as f:
                f.write(base64.b64decode(frame))
        except Exception as e:
            print(f"  (could not save frame: {e})")
        payload = "{data: " + json.dumps(json.dumps(describe_context(frame=frame))) + "}"
        try:
            reply = _ask_reasoner(payload, timeout=45)
        except SkipStep:
            misses += 1
            print("  (no suggestion this round)")
            continue
        if "not configured" in reply:
            raise SkipStep("reasoner not configured: " + reply[:200])
        payload_text = reply.strip()
        if payload_text.startswith("data:"):
            payload_text = payload_text[len("data:"):].strip()
            if len(payload_text) >= 2 and payload_text[0] in (chr(39), chr(34)) and payload_text[-1] == payload_text[0]:
                payload_text = payload_text[1:-1]
        desc = None
        try:
            desc = description_from_reply(json.loads(payload_text))
        except Exception:
            pass
        stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] frame -> {latest}")
        print(f"  cosmos: {desc or reply[:300]}")
        count += 1
    if count == 0:
        raise SkipStep(f"no frame->cosmos readout in {duration}s "
                       f"({misses} missed rounds; /camera_frame publishing? "
                       "find_master search grabs frames on demand)")
    return f"{count} frame->cosmos readouts in {duration}s; latest frame {latest}"

def step_find_master():
    ros2_pub("/find_master", "std_msgs/msg/Bool", "{data: true}")
    print("Mission started. Watch find_master_state; say stop or "
          "Ctrl-C here to cancel. Waiting up to 120 s...")
    deadline = time.time() + 120
    last = ""
    while time.time() < deadline:
        try:
            state = ros2_echo_once("/find_master_state", timeout=10)
        except SkipStep:
            break
        if state != last:
            print(f"  state: {state}")
            last = state
        if "DONE" in state or "IDLE" in state:
            break
    emergency_stop()
    return f"final state: {last or 'unknown'}"


ACTIONS = {name: fn for name, fn in [
    ("tts_piper", step_tts_piper), ("tts_fish", step_tts_fish),
    ("mic", step_mic), ("asr", step_asr), ("pantilt", step_pantilt),
    ("controller", step_controller), ("motors_bench", step_motors_bench),
    ("teleop", step_teleop), ("lidar", step_lidar),
    ("oakd", step_oakd), ("reasoner", step_reasoner),
    ("find_master", step_find_master), ("cam_cosmos", step_cam_cosmos)]}


def ask_result():
    while True:
        result = parse_result(input("Result [p]ass / [f]ail / [s]kip: "))
        if result:
            return result
        print("Type p, f, or s.")


def main(argv=None):
    date = datetime.date.today().isoformat()
    report = HwTestReport(date=date)
    print(f"AuRoRA hardware test — {len(STEPS)} steps. "
          "Enter runs a step, s skips it, Ctrl-C stops + saves.")
    try:
        for i, (step_id, title, what, warn) in enumerate(STEPS, 1):
            print(f"\n=== {i}/{len(STEPS)} {title}\n{what}")
            if warn:
                print(f"WARNING: {warn}")
            if input("Enter to run, s to skip: ").strip().lower() == "s":
                report.record(step_id, "skip", "skipped by tester")
                continue
            detail = ""
            try:
                detail = ACTIONS[step_id]()
            except SkipStep as e:
                print(f"SKIP: {e}")
                report.record(step_id, "skip", str(e))
                continue
            except subprocess.TimeoutExpired:
                print("Step timed out.")
                detail = "timeout"
            print(detail)
            result = ask_result()
            note = input("Note (optional): ").strip()
            report.record(step_id, result,
                          "; ".join(x for x in (detail, note) if x))
    except KeyboardInterrupt:
        print("\nInterrupted — stopping robot, saving report.")
        emergency_stop()
    path = f"hwtest-report-{date}.md"
    with open(path, "w") as f:
        f.write(report.render())
    print("\n" + report.render())
    print(f"Saved {path} — paste it back.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
