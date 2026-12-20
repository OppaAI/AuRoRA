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
    obstacle_stale: bool = False   # sensors stale -> obstacle untrusted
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
        # A stale obstacle reading must not hold ALERT forever:
        # sensors_node republishes the last nearest value even
        # when /scan goes stale (sensors_fresh=False).
        return (self.obstacle_m is not None
                and not self.obstacle_stale
                and self.obstacle_m < ALERT_DISTANCE_M)

    def state(self) -> tuple[str, tuple[int, int, int]]:
        """(label, colour) for the header badge; worst state wins."""
        if self.error:
            return "ERROR", C_ALERT
        if self.obstacle_close:
            return "ALERT", C_ALERT
        # Extra emotions from signals the robot already reports.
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


def format_display_status(ready: bool, frames: int, state: str,
                          error: str = "", retry_in_s: float = 0.0) -> str:
    """One-line LCD health for /display/status (never silent-blank).

    ready + frames>0 means frames really reached ShowImage; a black
    panel then is backlight/wiring.  not-ready names the exact
    connect/write error and when the next retry happens.
    """
    if ready:
        return f"ready frames={frames} state={state}"
    return (f"not-ready frames={frames} state={state} "
            f"retry_in={max(0.0, retry_in_s):.0f}s "
            f"error={error or 'unknown'}")


def reinit_due(now: float, last_reinit: float, interval_s: float) -> bool:
    """True when the panel self-heal re-init is due.

    A corrupted SPI command (DC/CS glitch) can put the ST7789 to
    sleep or turn the display off while frames keep pushing without
    error -- face deforms, then black, /display/status still ready.
    Periodic full Init() recovers it; interval <= 0 disables.
    """
    return interval_s > 0 and (now - last_reinit) >= interval_s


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




# --- cute animated face -------------------------------------------------
# Black panel, big white pill eyes close together, tiny mouth, pink
# blush, faint helmet arc. Original drawing with PIL primitives only:
# no assets, no fonts, no status text on the face. Emotion comes from
# RobotStatus.state(); animation is a pure function of `now` (seconds)
# so frames are deterministic and unit-testable. While SPEAKING the
# mouth height follows the audio volume (`mouth_open`, 0..1 RMS from
# speech_node's `audio_rms` topic); with no level (None) it falls back
# to a rhythmic fake flap so speech is still visible.

FACE_BG = (0, 0, 0)
FACE_EYE = (245, 248, 250)
FACE_MOUTH = (245, 248, 250)
FACE_BLUSH = (255, 140, 170)
FACE_HELMET = (70, 80, 95)
FACE_BAD = (255, 100, 100)
FACE_ACCENT = (120, 220, 255)
# Face sat too high on the real panel: shift the whole composition
# (eyes, mouth, blush, props, helmet arc) down by this many px in the
# 240px-tall landscape frame.  Tunable live via display.yaml
# `face_y_offset`; this is the code default.
FACE_Y_OFFSET = 18
# Blink held long enough to see at the WebUI 5fps poll (200ms/frame)
# and LCD 3Hz refresh: 0.34s closed guarantees at least one sampled
# frame, usually two.  The old 0.14s blink fell between polls.
BLINK_PERIOD = 3.2
BLINK_CLOSED = 0.34


def is_blinking(now: float) -> bool:
    return (now % BLINK_PERIOD) < BLINK_CLOSED


def mouth_open_height(level: float) -> float:
    """Mouth half-height in px for an audio RMS level (0..1).

    Speech RMS peaks around 0.3, so gain it up; monotonic in level,
    silence (0) is a nearly closed mouth.
    """
    return 2.0 + 20.0 * min(1.0, max(0.0, level * 2.2))


def _pill_eye(draw, cx, cy, w, h, colour=FACE_EYE):
    draw.rounded_rectangle([cx - w // 2, cy - h // 2,
                            cx + w // 2, cy + h // 2],
                           radius=min(w, h) // 2, fill=colour)


def _arc_eye(draw, cx, cy, w, happy=True, colour=FACE_EYE):
    """^ ^ happy eye (happy) or downward sleepy arc."""
    box = [cx - w // 2, cy - w // 3, cx + w // 2, cy + w // 3]
    draw.arc(box, 180, 360, fill=colour, width=7) if happy else \
        draw.arc(box, 20, 160, fill=colour, width=7)


def _blush(draw, cx, cy, dx):
    for sign in (-1, 1):
        bx = cx + sign * dx
        for i in range(3):
            draw.line([bx - 12 + i * 9, cy + 5, bx - 4 + i * 9, cy - 5],
                      fill=FACE_BLUSH, width=3)


def _render_core_face(status: RobotStatus, width: int = WIDTH,
                height: int = HEIGHT, now: float = 0.0,
                mouth_open: float | None = None,
                y_offset: int = FACE_Y_OFFSET):
    """Render the cute face as a PIL RGB image (clean, no text)."""
    from PIL import Image, ImageDraw
    import math

    img = Image.new("RGB", (width, height), FACE_BG)
    draw = ImageDraw.Draw(img)
    label, _colour = status.state()
    cx, cy = width // 2, height // 2 - height // 12 + y_offset
    if label == "EXCITED":
        cy += int(3 * math.sin(now * 8.0))       # happy bounce
    elif label == "SPEAKING":
        cy += int(2 * math.sin(now * 7.0))
    elif label == "ALERT":
        cy += int(3 * math.sin(now * 5.0))       # alert bounce
    elif label == "ERROR":
        cx += int(3 * math.sin(now * 9.0))       # error shake
    gap = max(34, width // 6)                    # eyes close together
    eye_w, eye_h = max(26, width // 8), max(44, height // 4)
    blink = is_blinking(now)
    my = cy + height // 4                        # mouth centre y

    # faint helmet arc over the top
    draw.arc([cx - width // 3, cy - height // 2, cx + width // 3,
              cy + height // 6], 180, 360, fill=FACE_HELMET, width=4)

    if label not in ("ALERT", "ERROR"):
        _blush(draw, cx, my - 6, gap + eye_w)

    # --- eyes, per emotion ---
    if label == "EXCITED":
        if blink:                                # eyelid lines
            for sign in (-1, 1):
                ex = cx + sign * gap
                draw.line([ex - eye_w // 2 - 4, cy,
                           ex + eye_w // 2 + 4, cy],
                          fill=FACE_EYE, width=7)
        else:
            _arc_eye(draw, cx - gap, cy, eye_w + 14, happy=True)
            _arc_eye(draw, cx + gap, cy, eye_w + 14, happy=True)
        for sx, sy in ((-1, -1), (1, -1)):       # sparkles
            px, py = cx + sx * (gap + eye_w), cy - eye_h // 2
            draw.line([px - 6, py, px + 6, py], fill=FACE_ACCENT, width=3)
            draw.line([px, py - 6, px, py + 6], fill=FACE_ACCENT, width=3)
    elif label == "SLEEPY":
        _arc_eye(draw, cx - gap, cy, eye_w + 10, happy=False)
        _arc_eye(draw, cx + gap, cy, eye_w + 10, happy=False)
        mx, myy = cx + gap + eye_w, cy - eye_h // 2   # crescent moon
        draw.ellipse([mx - 10, myy - 10, mx + 10, myy + 10],
                     fill=(255, 230, 150))
        draw.ellipse([mx - 3, myy - 13, mx + 13, myy + 7], fill=FACE_BG)
    elif label == "ERROR":
        for sign in (-1, 1):                     # red X X, pulsing
            ex = cx + sign * gap
            r = eye_w // 2 + int(2 * math.sin(now * 9.0))
            if blink:                            # eyelid line
                draw.line([ex - r - 4, cy, ex + r + 4, cy],
                          fill=FACE_BAD, width=8)
            else:
                draw.line([ex - r, cy - r, ex + r, cy + r],
                          fill=FACE_BAD, width=8)
                draw.line([ex - r, cy + r, ex + r, cy - r],
                          fill=FACE_BAD, width=8)
    elif label == "CONFUSED":
        _pill_eye(draw, cx - gap, cy - 6, eye_w, 5 if blink else eye_h)
        _pill_eye(draw, cx + gap, cy + 8, eye_w,
                  5 if blink else eye_h * 2 // 3)
        qx, qy = cx + gap + eye_w, cy - eye_h // 2
        draw.arc([qx - 8, qy - 10, qx + 8, qy + 6], 270, 90,
                 fill=FACE_ACCENT, width=4)
        draw.ellipse([qx - 2, qy + 10, qx + 2, qy + 14],
                     fill=FACE_ACCENT)
    elif label == "ALERT":
        # Wide eyes + brows + !, animated: blink squash, brow bob,
        # ! pulse (core ALERT ignored `now` -> identical every frame,
        # the static WebUI/LCD face while an obstacle stayed close).
        brow = int(2 * math.sin(now * 6.0))
        pulse = int(3 * abs(math.sin(now * 6.0)))
        for sign in (-1, 1):
            ex = cx + sign * gap
            _pill_eye(draw, ex, cy, eye_w + 8,
                      5 if blink else eye_h + 14)
            draw.line([ex - eye_w // 2, cy - eye_h // 2 - 16 + brow,
                       ex + eye_w // 2, cy - eye_h // 2 - 22 + brow],
                      fill=FACE_BAD, width=5)
            ix = cx + sign * (gap + eye_w + 6)
            draw.line([ix, cy - 18 - pulse, ix, cy + 4],
                      fill=FACE_BAD, width=5)
            draw.ellipse([ix - 3, cy + 10 + pulse,
                          ix + 3, cy + 16 + pulse], fill=FACE_BAD)
    else:
        # IDLE / MOVING / SPEAKING / THINKING / mission: pill eyes,
        # gaze drift (thinking looks up-right), blink squashes height.
        if label == "THINKING":
            gx, gy = 10, -12
        elif label == "SPEAKING":
            gx = int(6 * math.sin(now * 6.0))
            gy = int(4 * math.sin(now * 9.0))
        elif label == "MOVING":
            gx, gy = 0, -6
        else:
            gx = int(6 * math.sin(now * 0.7))
            gy = int(4 * math.sin(now * 0.5))
        h = 5 if blink else eye_h
        _pill_eye(draw, cx - gap + gx, cy + gy, eye_w, h)
        _pill_eye(draw, cx + gap + gx, cy + gy, eye_w, h)
        if label == "THINKING":                  # thought bubbles
            for i, r in enumerate((4, 7, 10)):
                bx = cx + gap + eye_w // 2 + i * 16
                by = cy - eye_h // 2 - i * 14
                draw.ellipse([bx - r, by - r, bx + r, by + r],
                             outline=FACE_ACCENT, width=3)

    # --- mouth ---
    if label == "SPEAKING" or (status.speaking
                               and label not in ("ERROR", "ALERT")):
        if mouth_open is None:                   # no level: fake flap
            open_h = 3 + 9 * abs(math.sin(now * 7.0))
        else:                                    # volume lips
            open_h = mouth_open_height(mouth_open)
        draw.ellipse([cx - 14, my - open_h, cx + 14, my + open_h],
                     fill=FACE_MOUTH)
    elif label == "EXCITED":                     # open D smile
        draw.pieslice([cx - 16, my - 14, cx + 16, my + 16], 0, 180,
                      fill=FACE_MOUTH)
    elif label == "ERROR":                       # zigzag
        pts = [(cx - 16 + i * 8, my + (5 if i % 2 else -5))
               for i in range(5)]
        draw.line(pts, fill=FACE_BAD, width=4)
    elif label == "ALERT":                       # small o
        draw.ellipse([cx - 7, my - 9, cx + 7, my + 9],
                     outline=FACE_BAD, width=4)
    elif label == "SLEEPY":                      # yawn
        draw.ellipse([cx - 9, my - 12, cx + 9, my + 12],
                     outline=FACE_MOUTH, width=4)
    elif label == "CONFUSED":                    # wavy
        pts = [(cx - 16 + i, my + (3 if (i // 5) % 2 else -3))
               for i in range(0, 33, 5)]
        draw.line(pts, fill=FACE_MOUTH, width=4)
    elif label == "THINKING":                    # tiny o, offset
        draw.ellipse([cx + 4, my - 5, cx + 14, my + 5], fill=FACE_MOUTH)
    else:                                        # tiny smile
        draw.arc([cx - 13, my - 9, cx + 13, my + 11], 20, 160,
                 fill=FACE_MOUTH, width=4)
    return img


def render_face(status: RobotStatus, width: int = WIDTH,
                height: int = HEIGHT, now: float = 0.0,
                mouth_open: float | None = None,
                y_offset: int = FACE_Y_OFFSET):
    """Cute face: 9 core states, 92-expression rotating library.

    ALERT/ERROR interrupt with the core face; SPEAKING keeps volume
    lips overriding the mouth; other states rotate their category
    pool (IDLE widest) on a deterministic seeded schedule.
    """
    label, _colour = status.state()
    if label in ("ALERT", "ERROR"):
        return _render_core_face(status, width, height, now,
                                 mouth_open, y_offset)
    from .face_expressions import pick_expression, render_expression
    expr = pick_expression(label, now)
    return render_expression(
        expr, width, height, now, mouth_open=mouth_open,
        speaking=bool(status.speaking), y_offset=y_offset)
