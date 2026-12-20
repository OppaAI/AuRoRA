"""Bench motor bridge: wheels off ground. Sim by default.

Usage: python -m base.bench [--port /dev/ttyTHS1] [--live]
Without --live nothing is sent to hardware. E-stop always available.
"""
import argparse, sys, time
from .motor_bridge import MotorLink
from .motor_core import STOP_COMMAND, motor_command
from .odom import parse_odom

CHECKLIST = [
    "Robot raised, tracks/wheels off ground, nothing can fall",
    "Battery charged, power switch reachable",
    "E-stop tested first: stop command, tracks halt",
    "Left track forward, then right, then both, low speed",
    "Odometry T=1001 lines arriving and parsed",
    "Stop on exit / Ctrl-C verified",
]

def run(link, live=False, speed=0.10, seconds=1.0, sleep=time.sleep):
    sent = []
    def send(data):
        sent.append(data)
        if live:
            link.send(data)
    send(STOP_COMMAND)                      # e-stop first
    # Raw ESP32 values: negative = forward on the Waveshare UGV.
    for left, right in [(-speed, 0), (0, -speed), (-speed, -speed), (speed, speed)]:
        send(motor_command(left, right)); sleep(seconds); send(STOP_COMMAND)
    return sent

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyTHS1")
    ap.add_argument("--live", action="store_true", help="actually drive motors")
    ap.add_argument("--speed", type=float, default=0.10)
    a = ap.parse_args(argv)
    print("Bench checklist:")
    for i, item in enumerate(CHECKLIST, 1):
        print(f" {i}. [ ] {item}")
    if a.live and input("All checked, wheels off ground? type YES: ") != "YES":
        return 2
    link = MotorLink(a.port) if a.live else None
    try:
        sent = run(link, live=a.live, speed=a.speed)
    except KeyboardInterrupt:
        sent = []
    finally:
        if link: link.stop()
    for s in sent: print(s.decode().strip())
    print("SIM only, no hardware driven." if not a.live else "Live bench done.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
