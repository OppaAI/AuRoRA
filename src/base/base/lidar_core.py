"""LDROBOT D500 (STL-19P / LD19-family) packet parser. Pure, no ROS.

Protocol (LD19 Development Manual V2.3, D500 is the LD19 successor
kit with the same UART protocol): one-way UART 230400 8N1, the
lidar streams 47-byte packets once spinning, no commands needed.

  byte 0     header 0x54
  byte 1     ver/len 0x2C (type 1, 12 points)
  bytes 2-3  rotation speed, deg/s, little-endian
  bytes 4-5  start angle, 0.01 deg, little-endian
  bytes 6-41 12 points x (distance mm LE uint16, intensity uint8)
  bytes 42-43 end angle, 0.01 deg, little-endian
  bytes 44-45 timestamp ms (wraps at 30000), little-endian
  byte 46    CRC-8, polynomial 0x4D, init 0x00, MSB-first,
             over bytes 0-45

Angles increase CLOCKWISE viewed from above, 0 deg = sensor front
(left-hand rule in the manual).  ROS LaserScan angles increase
counter-clockwise, so scan assembly negates the lidar angle.
Point angles interpolate start -> end, wrapping through 360.
Distance 0 = no return.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

HEADER = 0x54
VER_LEN = 0x2C
POINTS_PER_PACKET = 12
PACKET_LEN = 47
DEFAULT_BAUD = 230400
RANGE_MIN_M = 0.03
RANGE_MAX_M = 12.0


def _crc_table():
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = ((crc << 1) ^ 0x4D) & 0xFF if crc & 0x80 \
                else (crc << 1) & 0xFF
        table.append(crc)
    return table


_CRC_TABLE = _crc_table()


def crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc = _CRC_TABLE[(crc ^ b) & 0xFF]
    return crc


@dataclass
class Packet:
    speed_deg_s: int
    start_deg: float          # clockwise, 0 = front
    end_deg: float
    timestamp_ms: int
    points: list              # [(angle_deg_cw, distance_mm, intensity)]


def parse_packet(raw: bytes):
    """One 47-byte packet -> Packet, or None if header/CRC bad."""
    if len(raw) != PACKET_LEN or raw[0] != HEADER or raw[1] != VER_LEN:
        return None
    if crc8(raw[:PACKET_LEN - 1]) != raw[PACKET_LEN - 1]:
        return None
    u16 = lambda off: raw[off] | (raw[off + 1] << 8)
    start = u16(4) / 100.0
    end = u16(42) / 100.0
    span = (end - start) % 360.0
    step = span / (POINTS_PER_PACKET - 1) if span else 0.0
    points = []
    for i in range(POINTS_PER_PACKET):
        off = 6 + 3 * i
        points.append(((start + step * i) % 360.0,
                       u16(off), raw[off + 2]))
    return Packet(speed_deg_s=u16(2), start_deg=start, end_deg=end,
                  timestamp_ms=u16(44), points=points)


class PacketParser:
    """Incremental byte stream -> packets, resyncs on garbage."""

    def __init__(self):
        self._buf = bytearray()
        self.bad_crc = 0

    def feed(self, data: bytes):
        self._buf += data
        packets = []
        while True:
            idx = self._buf.find(bytes((HEADER, VER_LEN)))
            if idx < 0:
                # Keep a trailing lone HEADER: its VER_LEN may be
                # in the next chunk.
                keep = 1 if self._buf.endswith(bytes((HEADER,))) else 0
                del self._buf[:len(self._buf) - keep]
                break
            if idx:
                del self._buf[:idx]
            if len(self._buf) < PACKET_LEN:
                break
            packet = parse_packet(bytes(self._buf[:PACKET_LEN]))
            if packet is None:            # false sync / bad CRC
                self.bad_crc += 1
                del self._buf[0]
                continue
            del self._buf[:PACKET_LEN]
            packets.append(packet)
        return packets


@dataclass
class ScanAssembler:
    """Packets -> one 360 deg scan in ROS convention.

    ranges[i] is at angle_min + i*angle_increment, angle_min=-pi,
    counter-clockwise positive, 0 = robot front.  Empty bins and
    no-return points are inf (safety_core ignores non-finite).
    add_packet returns a completed (ranges, intensities, speed)
    when the packet start angle wraps past 0, else None.
    """
    bins: int = 720
    range_min_m: float = RANGE_MIN_M
    range_max_m: float = RANGE_MAX_M
    angle_offset_deg: float = 0.0   # mounting yaw, clockwise +
    _ranges: list = field(default=None, repr=False)
    _intensities: list = field(default=None, repr=False)
    _prev_start: float = field(default=None, repr=False)
    _speed_deg_s: int = field(default=0, repr=False)
    _filled: int = field(default=0, repr=False)

    def __post_init__(self):
        self._reset()

    @property
    def angle_min(self):
        return -math.pi

    @property
    def angle_increment(self):
        return 2.0 * math.pi / self.bins

    def _reset(self):
        self._ranges = [math.inf] * self.bins
        self._intensities = [0.0] * self.bins
        self._filled = 0

    def _bin(self, angle_deg_cw):
        ros = -math.radians(angle_deg_cw + self.angle_offset_deg)
        ros = (ros + math.pi) % (2.0 * math.pi) - math.pi
        return int(round((ros - self.angle_min)
                         / self.angle_increment)) % self.bins

    def add_packet(self, packet: Packet):
        completed = None
        if (self._prev_start is not None
                and packet.start_deg < self._prev_start - 180.0
                and self._filled):
            completed = (self._ranges, self._intensities,
                         self._speed_deg_s)
            self._reset()
        self._prev_start = packet.start_deg
        if packet.speed_deg_s:
            self._speed_deg_s = packet.speed_deg_s
        for angle_deg, dist_mm, intensity in packet.points:
            idx = self._bin(angle_deg)
            dist_m = dist_mm / 1000.0
            if dist_mm == 0 or not (self.range_min_m <= dist_m
                                    <= self.range_max_m):
                continue
            if math.isinf(self._ranges[idx]):
                self._filled += 1
            self._ranges[idx] = dist_m
            self._intensities[idx] = float(intensity)
        return completed

    def flush(self):
        """Partial scan (stale/timeout path); None if nothing yet."""
        if not self._filled:
            return None
        out = (self._ranges, self._intensities, self._speed_deg_s)
        self._reset()
        self._prev_start = None
        return out


def pick_port(candidates, configured="auto"):
    """Configured port, or auto-pick the lidar USB adapter.

    candidates: iterable of /dev/serial/by-id/* and/or
    /dev/ttyACM*/ttyUSB* paths (may be empty).
    configured="auto" prefers a known D500 kit adapter by-id
    entry (CP210x/Silicon Labs, or QinHeng 1a86 CH343-class
    "USB Single Serial" on ttyACM), then any by-id path, then
    /dev/ttyACM0, then /dev/ttyUSB0.  A non-auto configured
    value always wins.
    """
    if configured and configured != "auto":
        return configured
    cands = sorted(candidates or [])
    markers = ("cp210", "silicon_labs", "1a86", "ch343", "ch340",
               "usb_single_serial", "qinheng")
    for c in cands:
        low = c.lower()
        if "/by-id/" in low and any(m in low for m in markers):
            return c
    for c in cands:
        if "/by-id/" in c:
            return c
    for fallback in ("/dev/ttyACM0", "/dev/ttyUSB0"):
        if fallback in cands:
            return fallback
    return "/dev/ttyACM0"
