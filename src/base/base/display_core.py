"""Robot status model + LCD rendering (pure logic, no ROS, no hardware).

The Waveshare 1.5in panel is a 240x280 RGB565 screen.  This module
turns a RobotStatus snapshot into that image with PIL, so the layout
can be unit tested off-robot; display_node feeds it live ROS topics.

Colours follow the traffic-light scheme used by the Project Roadmap
plugin: green = ok/done, blue = busy, amber = thinking, red = alert.
"""
from __future__ import annotations

from dataclasses import dataclass

WIDTH = 240
HEIGHT = 280
ALERT_DISTANCE_M = 0.5

C_IDLE = (155, 230, 181)     # done / green
C_BUSY = (157, 180, 255)     # in-progress / blue
C_THINK = (200, 176, 122)    # todo / amber
C_ALERT = (255, 120, 120)    # error / red

BG = (14, 18, 22)
CARD = (23, 28, 34)
FG = (226, 232, 238)
FG_DIM = (145, 156, 168)

_FONT_PATHS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)
_FONT_BOLD_PATHS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


@dataclass
class RobotStatus:
    """Snapshot of everything the panel shows."""

    obstacle_m: float | None = None
    sensors_fresh: bool = False
    pan_deg: float | None = None
    tilt_deg: float | None = None
    mission_state: str = "unknown"
    speaking: bool = False
    thinking: bool = False
    moving: bool = False
    person: str = ""
    heard: str = ""
    reply: str = ""
    camera_seen: bool = False
    error: str = ""
    uptime_s: float = 0.0
    clock: str = "--:--:--"

    @property
    def obstacle_close(self) -> bool:
        return (self.obstacle_m is not None
                and self.obstacle_m < ALERT_DISTANCE_M)

    def state(self) -> tuple[str, tuple[int, int, int]]:
        """(label, colour) for the header badge; worst state wins."""
        if self.error:
            return "ERROR", C_ALERT
        if self.obstacle_close:
            return "ALERT", C_ALERT
        # Emotions beyond the original six, inspired by PyCozmo's
        # procedural-face expressions (MIT, zayfod/pycozmo): parameter
        # per identity via signals the robot already reports.
        if self.person and self.person.strip().lower() != "none":
            return "EXCITED", C_IDLE
        if "?" in (self.heard or ""):
            return "CONFUSED", C_THINK
        if self.moving:
            return "MOVING", C_BUSY
        if self.speaking:
            return "SPEAKING", C_BUSY
        if self.thinking:
            return "THINKING", C_THINK
        if self.uptime_s > 180:
            return "SLEEPY", C_BUSY
        if self.mission_state.lower() not in (
                "", "unknown", "idle", "done", "complete", "found", "failed"):
            return self.mission_state.upper()[:10], C_BUSY
        return "IDLE", C_IDLE


def _deg(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:+.0f}"


def _clip(text: str, width: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= width else text[:width - 1] + "…"


def format_rows(status: RobotStatus) -> list[tuple[str, str]]:
    """(label, value) pairs rendered on the panel, in order."""
    if status.obstacle_m is None:
        obstacle = "clear"
    else:
        obstacle = f"{status.obstacle_m:.2f} m"
    if status.pan_deg is None and status.tilt_deg is None:
        pan_tilt = "-"
    else:
        pan_tilt = f"{_deg(status.pan_deg)} / {_deg(status.tilt_deg)}"
    person = (status.person or "").strip() or "none"
    return [
        ("Obstacle", obstacle),
        ("Sensors", "OK" if status.sensors_fresh else "STALE"),
        ("Pan/Tilt", pan_tilt),
        ("Mission", status.mission_state or "unknown"),
        ("Person", _clip(person, 14)),
        ("Camera", "live" if status.camera_seen else "none"),
        ("Heard", _clip(status.heard, 26)),
        ("Reply", _clip(status.reply, 26)),
    ]


def format_footer(status: RobotStatus) -> str:
    minutes, seconds = divmod(int(max(0.0, status.uptime_s)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{status.clock}   up {hours:d}h{minutes:02d}m"


def _font(size: int, bold: bool = False):
    from PIL import ImageFont
    paths = _FONT_BOLD_PATHS if bold else _FONT_PATHS
    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_status(status: RobotStatus, width: int = WIDTH,
                  height: int = HEIGHT):
    """Render the status screen as a PIL RGB image."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    title_font = _font(16, bold=True)
    row_font = _font(11)
    small_font = _font(10)

    label, colour = status.state()

    # header band
    draw.rectangle([0, 0, width, 34], fill=colour)
    draw.text((8, 9), "AuRoRA", font=title_font, fill=(10, 14, 18))
    badge_w = draw.textlength(label, font=title_font)
    draw.text((width - 8 - badge_w, 9), label, font=title_font,
              fill=(10, 14, 18))

    # status card
    draw.rectangle([6, 40, width - 6, height - 30], fill=CARD)
    rows = format_rows(status)
    y = 47
    for row_label, row_value in rows:
        value_colour = FG
        if row_label == "Sensors" and row_value == "STALE":
            value_colour = C_THINK
        if row_label == "Obstacle" and status.obstacle_close:
            value_colour = C_ALERT
        if row_label == "Camera" and row_value == "none":
            value_colour = FG_DIM
        draw.text((14, y), row_label, font=row_font, fill=FG_DIM)
        draw.text((94, y), row_value, font=row_font, fill=value_colour)
        y += 20 if height <= 240 else 22

    # footer
    draw.text((10, height - 22), format_footer(status), font=small_font,
              fill=FG_DIM)
    if status.error:
        draw.text((10, height - 40), _clip(status.error, 34),
                  font=small_font, fill=C_ALERT)
    return img


def render_splash(text: str = "AuRoRA starting…", width: int = WIDTH,
                  height: int = HEIGHT):
    """Boot splash shown while the rest of the stack comes up."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    title_font = _font(18, bold=True)
    draw.rectangle([0, 0, width, 34], fill=C_IDLE)
    draw.text((8, 8), "AuRoRA", font=title_font, fill=(10, 14, 18))
    draw.text((10, height // 2 - 10), text, font=_font(12), fill=FG)
    return img



# --- animated robot face (pixel-art style) -------------------------------
# Cyan pixel-art face on a black panel, in the style of a toy-robot
# face screen: heart-shaped pixel eyes, a pixel smile, pink blush.
# Emotion comes from RobotStatus.state(); animation is a pure
# function of `now` (seconds) so frames are deterministic and
# unit-testable off-robot.

FACE_BG = (0, 0, 0)
FACE_EYE = (60, 230, 230)      # cyan
FACE_MOUTH = (120, 230, 230)
FACE_BLUSH = (255, 110, 160)   # pink cheeks
FACE_BAD = (255, 90, 90)       # error/alert tint

_HEART = (
    ".##.##",
    "######",
    "######",
    ".####.",
    "..##..",
    "..##..",
)

_XEYE = (
    "##..##",
    ".####.",
    "..##..",
    ".####.",
    "##..##",
)

_STAR = (
    "...#...",
    "...#...",
    "#######",
    ".#####.",
    "..###..",
    ".##.##.",
    "##...##",
)

_SMILE = (
    "##....##",
    "#......#",
    ".#....#.",
    "..####..",
)

_FROWN = (
    "..####..",
    ".#....#.",
    "#......#",
    "##....##",
)


def _px(draw, cx, cy, pattern, unit, colour):
    """Draw a pixel pattern centred on (cx, cy); '#' = filled."""
    rows = len(pattern)
    cols = max(len(row) for row in pattern)
    x0 = cx - (cols * unit) // 2
    y0 = cy - (rows * unit) // 2
    for r, row in enumerate(pattern):
        for c, ch in enumerate(row):
            if ch == "#":
                draw.rectangle(
                    [x0 + c * unit, y0 + r * unit,
                     x0 + (c + 1) * unit - 1, y0 + (r + 1) * unit - 1],
                    fill=colour)


def _px_line(draw, cx, cy, n, unit, colour):
    """Horizontal row of n pixels (blink / blush dashes)."""
    x0 = cx - (n * unit) // 2
    draw.rectangle([x0, cy, x0 + n * unit - 1, cy + unit - 1], fill=colour)


def _face_eyes(draw, cx, cy, gap, label, now, colour):
    lx, rx = cx - gap, cx + gap
    blink = (now % 3.2) < 0.15 and label in ("IDLE", "SPEAKING", "MOVING")
    if label == "SLEEPY":
        # closed eyes (heavy lids), dim
        _px_line(draw, lx, cy, 6, 4, FG_DIM)
        _px_line(draw, rx, cy, 6, 4, FG_DIM)
    elif label == "CONFUSED":
        # one wide heart, one squinting line
        _px(draw, lx, cy, _HEART, 4, FACE_EYE)
        _px_line(draw, rx, cy, 6, 4, FACE_EYE)
    elif label == "EXCITED":
        # star eyes
        _px(draw, lx, cy, _STAR, 4, FACE_EYE)
        _px(draw, rx, cy, _STAR, 4, FACE_EYE)
    elif label == "ERROR":
        _px(draw, lx, cy, _XEYE, 4, FACE_BAD)
        _px(draw, rx, cy, _XEYE, 4, FACE_BAD)
    elif label == "ALERT":
        # exclamation eyes
        _px(draw, lx, cy, ("##", "##", "##", "..", "##"), 4, FACE_BAD)
        _px(draw, rx, cy, ("##", "##", "##", "..", "##"), 4, FACE_BAD)
    elif blink:
        _px_line(draw, lx, cy, 6, 4, FACE_EYE)
        _px_line(draw, rx, cy, 6, 4, FACE_EYE)
    else:
        # pixel hearts; thinking pupils drift up, idle idles side-side
        shake = 1 if label == "THINKING" else 0
        dr = -4 if label == "THINKING" else (2 if now % 5.0 > 2.5 else -2)
        for ex in (lx, rx):
            _px(draw, ex + dr, cy + dr - shake, _HEART, 4, FACE_EYE)


def _face_mouth(draw, cx, cy, label, now, colour):
    if label == "SLEEPY":
        _px_line(draw, cx, cy, 3, 4, FG_DIM)
    elif label == "CONFUSED":
        pts = [(cx - 20 + i, cy + (2 if (i // 4) % 2 else -2)) for i in range(0, 41, 4)]
        draw.line(pts, fill=FACE_EYE, width=3)
    elif label == "EXCITED":
        _px(draw, cx, cy, _SMILE, 5, FACE_MOUTH)
    elif label == "ERROR":
        _px(draw, cx, cy, _FROWN, 4, FACE_BAD)
    elif label == "ALERT":
        _px(draw, cx, cy, ("####", "####", "####"), 4, FACE_BAD)
    elif label == "SPEAKING":
        # talking: smile squashes/expands with a fast rhythm
        scale = 1.0 + 0.35 * abs(__import__("math").sin(now * 7.0))
        unit = max(2, int(4 * scale))
        _px(draw, cx, cy, _SMILE, unit, FACE_MOUTH)
    elif label == "THINKING":
        _px_line(draw, cx, cy, 4, 4, FACE_MOUTH)
    else:  # IDLE / MOVING / mission states: happy smile
        _px(draw, cx, cy, _SMILE, 4, FACE_MOUTH)


def render_face(status: RobotStatus, width: int = WIDTH,
                height: int = HEIGHT, now: float = 0.0):
    """Render the pixel-art robot face as a PIL RGB image."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), FACE_BG)
    draw = ImageDraw.Draw(img)
    label, colour = status.state()
    cx, cy = width // 2, height // 2 - 16
    gap = min(width // 5, 52)

    _face_eyes(draw, cx, cy, gap, label, now, colour)
    _face_mouth(draw, cx, cy + height // 4, label, now, colour)

    # pink pixel blush under each eye (like the reference robot)
    blush = FACE_BAD if label in ("ALERT", "ERROR") else FACE_BLUSH
    for ex in (cx - gap, cx + gap):
        _px_line(draw, ex, cy + 22, 5, 3, blush)

    if label == "SLEEPY":
        import math as _math
        zz = int(6 + 4 * _math.sin(now * 1.5))
        draw.text((cx + gap + 22, cy - 44 + zz), "Z", font=_font(16, bold=True), fill=FG_DIM)
        draw.text((cx + gap + 34, cy - 58 + zz), "z", font=_font(12, bold=True), fill=FG_DIM)
    if label == "CONFUSED":
        draw.text((cx + gap + 26, cy - 52), "?", font=_font(24, bold=True), fill=FACE_EYE)
    draw.text((8, 6), "AuRoRA", font=_font(12, bold=True), fill=FG_DIM)
    badge_w = draw.textlength(label, font=_font(12, bold=True))
    draw.text((width - 8 - badge_w, 6), label,
              font=_font(12, bold=True), fill=colour)
    draw.text((8, height - 18), format_footer(status),
              font=_font(10), fill=FG_DIM)
    if status.error:
        draw.text((width - 8 - draw.textlength(_clip(status.error, 20),
                    font=_font(10)), height - 18),
                  _clip(status.error, 20), font=_font(10), fill=C_ALERT)
    return img
