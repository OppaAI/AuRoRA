"""Autostart Embedl Cosmos3-Edge with AuRoRA launch.

base.launch.py runs this once (embedl:=false opts out). Idempotent:
if the Embedl Unix socket is already live, do nothing; if it is
missing and the embedl binary is found (PATH, then ~/.local/bin),
start `embedl serve <model> -d` detached so launch never waits on
model load; if the binary is missing, warn and exit 0 — the stack
runs degraded (reasoner answers wait) instead of crashing.
The reasoner connects per request, so a socket that appears after
launch is picked up on the next request, no restart needed.
"""
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

MODEL = "nvidia/cosmos3-edge/orin-nano-super"
SOCKET_REL = (".embedl", "run",
              "nvidia--cosmos3-edge--orin-nano-super", "embedl.sock")


def default_socket_path(home=None):
    """Embedl serve socket: ~/.embedl/run/<model>/embedl.sock."""
    base = Path(home).expanduser() if home else Path.home()
    return str(base.joinpath(*SOCKET_REL))


def find_embedl(home=None, which=shutil.which):
    """embedl binary: PATH first, then ~/.local/bin/embedl."""
    found = which("embedl")
    if found:
        return found
    base = Path(home).expanduser() if home else Path.home()
    candidate = base / ".local" / "bin" / "embedl"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def socket_live(path, timeout=0.5):
    """True if something accepts connections on the Unix socket.
    A stale socket file (refused) counts as not live."""
    if not path or not os.path.exists(path):
        return False
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(path)
        return True
    except OSError:
        return False
    finally:
        sock.close()


def decide(enabled, live, binary):
    """Pure autostart decision: skip-disabled / already-running /
    start / not-found."""
    if not enabled:
        return "skip-disabled"
    if live:
        return "already-running"
    if binary:
        return "start"
    return "not-found"


def ensure_embedl(enabled=True, socket_path=None, binary="auto",
                  home=None, popen=subprocess.Popen, log=print):
    """Start Embedl serve detached if needed. Returns the decision.
    binary="auto" looks it up; None means known-missing (tests).
    Never raises: autostart failure must not crash the stack."""
    path = socket_path or default_socket_path(home)
    if binary == "auto":
        binary = find_embedl(home) if enabled else None
    action = decide(enabled, socket_live(path), binary)
    if action == "skip-disabled":
        log("embedl autostart disabled (embedl:=false); "
            "reasoner needs a manually started Embedl")
    elif action == "already-running":
        log(f"embedl already running (socket {path}); not starting")
    elif action == "not-found":
        log("embedl binary not found on PATH or ~/.local/bin; "
            "reasoner degraded until Embedl is started manually: "
            f"embedl serve {MODEL} -d")
    else:
        log(f"starting embedl serve {MODEL} -d (socket {path}); "
            "reasoner picks it up when the socket appears")
        try:
            popen([binary, "serve", MODEL, "-d"],
                  stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL,
                  stdin=subprocess.DEVNULL,
                  start_new_session=True, close_fds=True)
        except OSError as exc:
            log(f"embedl autostart failed ({exc}); reasoner degraded, "
                f"start manually: embedl serve {MODEL} -d")
            return "start-failed"
    return action


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    enabled = "--disabled" not in argv
    socket_path = (os.environ.get("REASONER_SOCKET") or "").strip() \
        or None
    ensure_embedl(enabled=enabled, socket_path=socket_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
