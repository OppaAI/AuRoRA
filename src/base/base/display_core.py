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




# --- animated robot face (Cozmo-style procedural) ------------------------
# Rounded white eyes with pupils and lids on a black panel, in the
# style of PyCozmo's procedural face (MIT, zayfod/pycozmo): eye
# position/scale/tilt/lids are the expression parameters, and the
# face generator adds saccades + blinks. Emotion comes from
# RobotStatus.state(); animation is a pure function of `now`
# (seconds) so frames are deterministic and unit-testable.
# A small mouth is included (Cozmo itself has none) so speech is
# visible as rhythmic mouth movement while SPEAKING.

FACE_BG = (0, 0, 0)
FACE_EYE = (235, 240, 245)
FACE_LID = (120, 130, 140)
FACE_MOUTH = (220, 228, 235)
FACE_BAD = (255, 100, 100)


def _cozmo_eye(draw_img, cx, cy, scale_x, scale_y, tilt, pupil_dx, pupil_dy,
               pupil_r, colour):
    """Draw one eye: rounded white rect + pupil, optionally tilted."""
    from PIL import Image, ImageDraw

    w, h = int(38 * scale_x), int(54 * scale_y)
    tile = Image.new("RGBA", (max(8, w + 16), max(8, h + 16)), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    x0, y0 = 8, 8
    td.rounded_rectangle([x0, y0, x0 + w - 1, y0 + h - 1],
                         radius=min(w, h) // 2, fill=colour)
    pw, ph = int(w * 0.42), int(h * 0.42)
    px = x0 + (w - pw) // 2 + pupil_dx
    py = y0 + (h - ph) // 2 + pupil_dy
    td.ellipse([px, py, px + pw - 1, py + ph - 1], fill=(10, 12, 16))
    # tiny glint
    gx, gy = px + pw // 4, py + ph // 4
    td.ellipse([gx, gy, gx + 3, gy + 3], fill=(255, 255, 255))
    if pupil_r is not None:  # shrink pupil (alert)
        pass
    if tilt:
        tile = tile.rotate(tilt, resample=Image.NEAREST, expand=True)
    draw_img.paste(tile, (int(cx - tile.width / 2), int(cy - tile.height / 2)),
                   tile)


def render_face(status: RobotStatus, width: int = WIDTH,
                height: int = HEIGHT, now: float = 0.0,
                mouth_open: float | None = None):
    """Render the Cozmo-style procedural face as a PIL RGB image."""
    from PIL import Image, ImageDraw
    import math

    img = Image.new("RGB", (width, height), FACE_BG)
    draw = ImageDraw.Draw(img)
    label, colour = status.state()
    cx, cy = width // 2, height // 2 - 14
    gap = min(width // 6, 46)

    # --- per-emotion eye parameters (PyCozmo-style) ---
    blink = (now % 3.2) < 0.15  # PyCozmo blink: squashed lids
    if label == "SLEEPY":
        sx, sy = 1.0, 0.22     # heavy lids
        pdx, pdy = 0, 8
        tilt, tint = 0, FACE_LID
    elif label == "ALERT":
        sx, sy = 1.25, 1.25    # wide eyes, tiny pupils
        pdx, pdy = 0, 0
        tilt, tint = 0, FACE_BAD
    elif label == "ERROR":
        sx, sy = 1.0, 0.35     # squint
        pdx, pdy = 0, 8
        tilt, tint = 0, FACE_BAD
    elif label == "CONFUSED":
        sx, sy = 1.0, 1.0
        pdx, pdy = -10, -10    # opposite saccades
        tilt, tint = -8, FACE_EYE
    elif label == "EXCITED":
        sx, sy = 1.2, 1.2
        pdx, pdy = 0, -8
        tilt, tint = 0, FACE_EYE
        cy += int(3 * math.sin(now * 8.0))  # happy bounce
    elif label == "THINKING":
        sx, sy = 1.0, 1.0
        pdx, pdy = 0, -9
        tilt, tint = 0, FACE_EYE
    elif label == "MOVING":
        sx, sy = 1.0, 0.85     # content squash
        pdx, pdy = 0, -6
        tilt, tint = 0, FACE_EYE
    elif label == "SPEAKING":
        sx, sy = 1.0, 1.0
        pdx = int(8 * math.sin(now * 6.0))   # fast saccades
        pdy = int(5 * math.sin(now * 9.0))
        tilt, tint = 0, FACE_EYE
        cy += int(2 * math.sin(now * 7.0))
    else:  # IDLE / mission states: slow drift saccades
        sx, sy = 1.0, 1.0
        pdx = int(4 * math.sin(now * 0.7))
        pdy = int(3 * math.sin(now * 0.5))
        tilt, tint = 0, FACE_EYE

    if blink and label not in ("SLEEPY", "ERROR"):
        sy = 0.08               # blink: almost-closed lids
        tint = FACE_LID

    # alert: pupils shrink to dots
    pr = 1 if label == "ALERT" else None
    if label == "CONFUSED":
        _cozmo_eye(img, cx - gap, cy, sx, sy, -tilt, -pdx, pdy, pr, tint)
        _cozmo_eye(img, cx + gap, cy, sx, sy, tilt, pdx, -pdy, pr, tint)
    else:
        _cozmo_eye(img, cx - gap, cy, sx, sy, tilt, pdx, pdy, pr, tint)
        _cozmo_eye(img, cx + gap, cy, sx, sy, -tilt, pdx, pdy, pr, tint)

    # --- mouth ---
    my = cy + height // 4
    if label in ("ERROR",):
        draw.arc([cx - 14, my, cx + 14, my + 14], 200, 340, fill=FACE_BAD, width=3)
    elif label == "ALERT":
        draw.ellipse([cx - 6, my - 8, cx + 6, my + 8], outline=FACE_BAD, width=3)
    elif label == "SPEAKING":
        if mouth_open is None:  # no audio sync: rhythmic talk
            open_h = 3 + 8 * abs(math.sin(now * 7.0))
        else:  # audio RMS from the TTS playback (0..1), gained up:
            # speech RMS peaks ~0.3, so amplify for a visible mouth
            open_h = 2 + 20 * min(1.0, max(0.0, mouth_open * 2.2))
        draw.ellipse([cx - 13, my - open_h, cx + 13, my + open_h],
                     outline=FACE_MOUTH, width=3)
    elif label == "SLEEPY":
        draw.line([cx - 7, my, cx + 7, my], fill=FG_DIM, width=3)
    elif label == "CONFUSED":
        pts = [(cx - 14 + i, my + (2 if (i // 4) % 2 else -2)) for i in range(0, 29, 4)]
        draw.line(pts, fill=FACE_MOUTH, width=3)
    elif label == "THINKING":
        draw.ellipse([cx - 5, my - 3, cx + 5, my + 3], fill=FACE_MOUTH)
    else:  # IDLE / MOVING / EXCITED: smile
        draw.arc([cx - 15, my - 10, cx + 15, my + 12], 20, 160, fill=FACE_MOUTH, width=3)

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
