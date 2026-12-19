"""Tests for D500 lidar parser + scan assembly (no ROS/serial)."""
import math
import os

import yaml

from base.lidar_core import (PacketParser, ScanAssembler, crc8,
                             parse_packet, pick_port)


def make_packet(start_deg=0.0, end_deg=8.8, speed=3600,
                dist_mm=1000, intensity=200, timestamp=1234):
    raw = bytearray(47)
    raw[0], raw[1] = 0x54, 0x2C
    raw[2:4] = speed.to_bytes(2, "little")
    raw[4:6] = int(start_deg * 100).to_bytes(2, "little")
    for i in range(12):
        off = 6 + 3 * i
        raw[off:off + 2] = dist_mm.to_bytes(2, "little")
        raw[off + 2] = intensity
    raw[42:44] = int(end_deg * 100).to_bytes(2, "little")
    raw[44:46] = timestamp.to_bytes(2, "little")
    raw[46] = crc8(bytes(raw[:46]))
    return bytes(raw)


def test_crc8_table_head_matches_manual():
    # LD19 manual CRC table starts 00 4d 9a d7 79 34 e3 ae ...
    assert [crc8(bytes([i])) for i in range(8)] == \
        [0x00, 0x4D, 0x9A, 0xD7, 0x79, 0x34, 0xE3, 0xAE]


def test_parse_valid_packet():
    p = parse_packet(make_packet(start_deg=10.0, end_deg=18.8))
    assert p.speed_deg_s == 3600 and p.timestamp_ms == 1234
    assert len(p.points) == 12
    assert p.points[0] == (10.0, 1000, 200)
    assert abs(p.points[-1][0] - 18.8) < 1e-9
    assert abs(p.points[1][0] - 10.8) < 1e-9


def test_parse_rejects_bad_crc_header_len():
    raw = bytearray(make_packet())
    raw[10] ^= 0xFF
    assert parse_packet(bytes(raw)) is None
    assert parse_packet(b"\x54\x2c" + bytes(45)) is None
    assert parse_packet(make_packet()[:46]) is None


def test_angle_wrap_interpolation():
    p = parse_packet(make_packet(start_deg=356.0, end_deg=4.8))
    angles = [a for a, _, _ in p.points]
    assert angles[0] == 356.0 and abs(angles[-1] - 4.8) < 1e-9
    assert any(a < 10.0 for a in angles[1:])      # wrapped past 0
    assert all(0.0 <= a < 360.0 for a in angles)


def test_parser_resync_garbage_partial_bad_crc():
    good = make_packet()
    bad = bytearray(make_packet(start_deg=90.0, end_deg=98.8))
    bad[20] ^= 0xFF
    parser = PacketParser()
    assert parser.feed(b"\x00\xff\x54") == []       # partial header
    out = parser.feed(b"\x00garbage" + bytes(bad) + good[:20])
    assert out == []                                # good incomplete
    out = parser.feed(good[20:] + good)
    assert len(out) == 2 and parser.bad_crc >= 1


def test_scan_bins_front_and_clockwise_flip():
    asm = ScanAssembler(bins=360)
    # Lidar 0 deg = front -> ROS angle 0 -> bin 180 of 360.
    asm.add_packet(parse_packet(
        make_packet(start_deg=0.0, end_deg=0.0, dist_mm=500)))
    # Lidar 90 deg clockwise = robot right -> ROS -90 deg -> bin 90.
    asm.add_packet(parse_packet(
        make_packet(start_deg=90.0, end_deg=90.0, dist_mm=700)))
    ranges, intensities, speed = asm.flush()
    assert ranges[180] == 0.5 and intensities[180] == 200.0
    assert ranges[90] == 0.7
    assert speed == 3600
    assert asm.flush() is None


def test_scan_no_return_and_out_of_range_are_inf():
    asm = ScanAssembler(bins=360)
    asm.add_packet(parse_packet(make_packet(dist_mm=0)))
    asm.add_packet(parse_packet(
        make_packet(start_deg=90.0, end_deg=90.0, dist_mm=20000)))
    asm.add_packet(parse_packet(
        make_packet(start_deg=180.0, end_deg=180.0, dist_mm=1000)))
    ranges, _, _ = asm.flush()
    assert sum(1 for r in ranges if math.isfinite(r)) == 1
    assert ranges[0] == 1.0            # lidar 180 = behind, ROS pi


def test_revolution_completes_scan():
    asm = ScanAssembler(bins=360)
    done = None
    for start in range(0, 360, 30):
        done = asm.add_packet(parse_packet(make_packet(
            start_deg=float(start), end_deg=start + 8.8)))
        assert done is None
    done = asm.add_packet(parse_packet(
        make_packet(start_deg=2.0, end_deg=10.8)))
    assert done is not None
    ranges, _, _ = done
    assert sum(1 for r in ranges if math.isfinite(r)) >= 12


def test_pick_port():
    by_id = ["/dev/serial/by-id/usb-FTDI_FT232-if00-port0",
             "/dev/serial/by-id/usb-Silicon_Labs_CP2102-if00-port0"]
    assert pick_port(by_id, "auto") == by_id[1]
    ch343 = ["/dev/serial/by-id/usb-FTDI_FT232-if00-port0",
             "/dev/serial/by-id/usb-1a86_USB_Single_Serial-if00",
             "/dev/ttyACM0"]
    assert pick_port(ch343, "auto") == ch343[1]
    assert pick_port(["/dev/ttyUSB0", "/dev/ttyACM0"],
                     "auto") == "/dev/ttyACM0"
    assert pick_port([], "auto") == "/dev/ttyACM0"
    assert pick_port(by_id, "/dev/ttyUSB3") == "/dev/ttyUSB3"


def test_node_imports_without_ros_or_serial_hardware():
    import base.lidar_node as lidar_node
    assert callable(lidar_node.main)


def test_lidar_yaml_and_launch_wiring():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "config", "lidar.yaml")) as f:
        params = yaml.safe_load(f)["lidar_node"]["ros__parameters"]
    assert params["port"] == "auto"
    assert params["baud"] == 230400
    assert params["scan_topic"] == "/scan"
    assert params["frame_id"] == "lidar_link"
    with open(os.path.join(here, "..", "launch",
                           "base.launch.py")) as f:
        launch = f.read()
    assert "lidar_node" in launch
    assert "ldlidar_node" not in launch
