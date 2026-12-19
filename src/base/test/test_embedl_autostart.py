"""Embedl autostart decision logic + launch wiring. Pure, no ROS,
no real embedl binary, no real socket server beyond a temp one."""
import os
import socket

from base.embedl_autostart import (MODEL, decide, default_socket_path,
                                   ensure_embedl, find_embedl,
                                   socket_live)


def test_decide_matrix():
    assert decide(False, False, "/bin/embedl") == "skip-disabled"
    assert decide(False, True, "/bin/embedl") == "skip-disabled"
    assert decide(True, True, "/bin/embedl") == "already-running"
    assert decide(True, True, None) == "already-running"
    assert decide(True, False, "/bin/embedl") == "start"
    assert decide(True, False, None) == "not-found"


def test_default_socket_path_home_relative():
    path = default_socket_path("/home/robot")
    assert path == ("/home/robot/.embedl/run/"
                    "nvidia--cosmos3-edge--orin-nano-super/embedl.sock")


def test_find_embedl_path_then_local_bin(tmp_path):
    assert find_embedl(tmp_path, which=lambda _: "/usr/bin/embedl") \
        == "/usr/bin/embedl"
    local = tmp_path / ".local" / "bin" / "embedl"
    local.parent.mkdir(parents=True)
    local.write_text("#!/bin/sh\n")
    assert find_embedl(tmp_path, which=lambda _: None) is None
    local.chmod(0o755)
    assert find_embedl(tmp_path, which=lambda _: None) == str(local)


def test_socket_live_missing_stale_and_live(tmp_path):
    path = str(tmp_path / "embedl.sock")
    assert socket_live(path) is False
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)
    try:
        assert socket_live(path) is True
    finally:
        srv.close()
    # stale socket file left behind: refused, not live
    assert socket_live(path) is False


def _fake_popen(calls):
    def popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return object()
    return popen


def test_ensure_starts_detached_when_socket_missing(tmp_path):
    calls, logs = [], []
    action = ensure_embedl(
        socket_path=str(tmp_path / "embedl.sock"),
        binary="/home/robot/.local/bin/embedl",
        popen=_fake_popen(calls), log=logs.append)
    assert action == "start"
    cmd, kwargs = calls[0]
    assert cmd == ["/home/robot/.local/bin/embedl", "serve", MODEL, "-d"]
    assert kwargs["start_new_session"] is True
    assert any("starting embedl" in line for line in logs)


def test_ensure_skips_when_socket_live(tmp_path):
    path = str(tmp_path / "embedl.sock")
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)
    calls, logs = [], []
    try:
        action = ensure_embedl(socket_path=path, binary="/bin/embedl",
                               popen=_fake_popen(calls),
                               log=logs.append)
    finally:
        srv.close()
    assert action == "already-running"
    assert calls == []
    assert any("already running" in line for line in logs)


def test_ensure_disabled_and_not_found_never_start(tmp_path):
    calls, logs = [], []
    missing = str(tmp_path / "embedl.sock")
    assert ensure_embedl(enabled=False, socket_path=missing,
                         binary="/bin/embedl",
                         popen=_fake_popen(calls),
                         log=logs.append) == "skip-disabled"
    assert ensure_embedl(socket_path=missing, binary=None,
                         home=str(tmp_path),
                         popen=_fake_popen(calls),
                         log=logs.append) == "not-found"
    assert calls == []
    assert any("not found" in line for line in logs)


def test_ensure_start_failure_degrades(tmp_path):
    def boom(cmd, **kwargs):
        raise OSError("exec format error")
    logs = []
    action = ensure_embedl(
        socket_path=str(tmp_path / "embedl.sock"),
        binary="/bin/embedl", popen=boom, log=logs.append)
    assert action == "start-failed"
    assert any("degraded" in line for line in logs)


def test_launch_wiring_embedl_arg_default_true():
    launch = os.path.join(os.path.dirname(__file__), "..", "launch",
                          "base.launch.py")
    with open(launch) as f:
        text = f.read()
    assert 'DeclareLaunchArgument("embedl", default_value="true")' \
        in text
    assert 'executable="embedl_autostart"' in text
    assert 'IfCondition(LaunchConfiguration("embedl"))' in text
