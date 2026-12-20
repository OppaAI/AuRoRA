"""Original parametric expression library for the cute LCD face.

92 named animations, all drawn from PIL primitives (no assets, no
fonts, no copied expression set).  Each entry is a distinct
combination of eye shape, mouth shape, prop/icon, accent colour,
gaze and bounce; animation is a pure function of ``now`` seconds
(blink, gaze drift, prop bobbing, bounce), so every frame is
deterministic and unit-testable.

Scheduling: the 9 core robot states keep priority.  ALERT/ERROR
interrupt everything (rendered by display_core's core face);
SPEAKING keeps volume lips overriding the mouth; the other states
rotate through their category pool every few seconds with a
deterministic seeded shuffle, IDLE drawing from the widest pool.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

BG = (0, 0, 0)
EYE = (245, 248, 250)
# Same blink timing as display_core: held 0.34s so the WebUI 5fps
# poll (200ms/frame) always samples it; 0.14s fell between polls.
BLINK_PERIOD = 3.2
BLINK_CLOSED = 0.34


def is_blinking(now: float) -> bool:
    return (now % BLINK_PERIOD) < BLINK_CLOSED
BLUSH = (255, 140, 170)
HELMET = (70, 80, 95)
ACCENTS = {
    "cyan": (120, 220, 255), "pink": (255, 140, 190),
    "gold": (255, 210, 110), "green": (140, 240, 170),
    "violet": (190, 160, 255), "red": (255, 110, 110),
    "orange": (255, 170, 100), "white": (245, 248, 250),
}


@dataclass(frozen=True)
class Expression:
    name: str
    category: str
    eye: str
    mouth: str
    prop: str
    accent: str = "cyan"
    gaze: tuple = (0, 0)
    blush: bool = True
    bounce: float = 0.0


def _e(name, cat, eye, mouth, prop, accent="cyan", gaze=(0, 0),
       blush=True, bounce=0.0):
    return Expression(name, cat, eye, mouth, prop, accent, gaze,
                      blush, bounce)


EXPRESSIONS = (
    # --- idle (12): calm variety for the default rotation ---
    _e("idle_calm", "idle", "pill", "smile", "none"),
    _e("idle_look_left", "idle", "pill", "smile", "none", gaze=(-12, 0)),
    _e("idle_look_right", "idle", "pill", "tiny_o", "none", gaze=(12, 0)),
    _e("idle_look_up", "idle", "pill", "smile", "sparkles", gaze=(0, -12)),
    _e("idle_look_down", "idle", "half", "flat", "none", gaze=(0, 10)),
    _e("idle_wink_left", "idle", "wink_l", "grin", "sparkles", "gold"),
    _e("idle_wink_right", "idle", "wink_r", "cat", "none", "pink"),
    _e("idle_dot_eyes", "idle", "dot", "tiny_o", "bubbles"),
    _e("idle_ring_eyes", "idle", "ring", "smile", "none", "violet"),
    _e("idle_hum", "idle", "arc_happy", "cat", "music", "violet"),
    _e("idle_curious", "idle", "wide", "tiny_o", "question", "gold"),
    _e("idle_content", "idle", "arc_happy", "smile", "leaf", "green"),
    # --- happy (12) ---
    _e("happy_grin", "happy", "arc_happy", "grin", "sparkles", "gold",
       bounce=3),
    _e("happy_laugh", "happy", "arc_happy", "open", "stars", "gold",
       bounce=5),
    _e("happy_bounce", "happy", "pill", "grin", "none", "cyan", bounce=6),
    _e("happy_tongue", "happy", "wink_l", "tongue", "sparkles", "pink"),
    _e("happy_cat", "happy", "arc_happy", "cat", "paw", "pink", bounce=2),
    _e("happy_star_eyes", "happy", "star", "open", "stars", "gold"),
    _e("happy_party", "happy", "arc_happy", "grin", "balloon", "violet",
       bounce=4),
    _e("happy_music", "happy", "pill", "open", "music", "cyan", bounce=3),
    _e("happy_sunshine", "happy", "arc_happy", "grin", "sun", "gold"),
    _e("happy_butterfly", "happy", "wide", "smile", "butterfly", "pink",
       gaze=(8, -8)),
    _e("happy_cheer", "happy", "gt_lt", "open", "stars", "orange",
       bounce=5),
    _e("happy_giggle", "happy", "arc_happy", "cat", "bubbles", "cyan",
       bounce=2),
    # --- love (8) ---
    _e("love_hearts", "love", "heart", "smile", "hearts", "pink"),
    _e("love_shy", "love", "half", "cat", "heart", "pink", gaze=(-8, 6)),
    _e("love_beat", "love", "heart", "open", "pulse", "red", bounce=2),
    _e("love_flower", "love", "arc_happy", "smile", "flower", "pink"),
    _e("love_kiss", "love", "wink_r", "kiss", "heart", "pink"),
    _e("love_dreamy", "love", "ring", "smile", "hearts", "violet",
       gaze=(0, -8)),
    _e("love_blush", "love", "pill", "tiny_o", "hearts", "pink",
       gaze=(0, 6)),
    _e("love_gift", "love", "star", "grin", "gift", "red", bounce=3),
    # --- sleepy (8) ---
    _e("sleepy_yawn", "sleepy", "arc_sleepy", "yawn", "moon", "gold",
       blush=False),
    _e("sleepy_zzz", "sleepy", "closed", "flat", "zzz", "cyan",
       blush=False),
    _e("sleepy_nod", "sleepy", "half", "tiny_o", "moon", "violet",
       bounce=1),
    _e("sleepy_dream", "sleepy", "closed", "smile", "stars", "violet",
       blush=False),
    _e("sleepy_stretch", "sleepy", "arc_sleepy", "open", "sun", "orange"),
    _e("sleepy_heavy", "sleepy", "half", "flat", "zzz", "cyan", gaze=(0, 8)),
    _e("sleepy_night", "sleepy", "dot", "yawn", "moon", "gold",
       blush=False),
    _e("sleepy_cozy", "sleepy", "arc_happy", "cat", "steam", "orange"),
    # --- thinking (8) ---
    _e("think_bubbles", "thinking", "pill", "tiny_o", "bubbles", "cyan",
       gaze=(10, -12)),
    _e("think_gear", "thinking", "ring", "flat", "gear", "gold",
       gaze=(0, -10)),
    _e("think_idea", "thinking", "wide", "open", "bulb", "gold",
       bounce=2),
    _e("think_calculate", "thinking", "narrow", "flat", "numbers", "cyan",
       gaze=(-10, -6)),
    _e("think_plan", "thinking", "pill", "smile", "check", "green",
       gaze=(10, -6)),
    _e("think_search", "thinking", "wide", "tiny_o", "magnify", "cyan",
       gaze=(-12, 4)),
    _e("think_clock", "thinking", "half", "flat", "clock", "violet",
       gaze=(0, -12)),
    _e("think_spark", "thinking", "star", "grin", "bulb", "orange"),
    # --- confused (6) ---
    _e("confused_question", "confused", "asym", "wavy", "question", "gold"),
    _e("confused_dizzy", "confused", "spiral", "wavy", "stars", "violet"),
    _e("confused_sweat", "confused", "wide", "zigzag", "sweat", "cyan"),
    _e("confused_tilt", "confused", "asym", "tiny_o", "question", "pink",
       gaze=(-8, -4)),
    _e("confused_what", "confused", "dot", "open", "exclaim", "orange"),
    _e("confused_lost", "confused", "ring", "frown", "magnify", "cyan",
       gaze=(12, 6)),
    # --- alert (6): registry variety; core ALERT still interrupts ---
    _e("alert_wide", "alert", "wide", "tiny_o", "exclaim", "red",
       blush=False),
    _e("alert_brows", "alert", "brows", "flat", "exclaim", "red",
       blush=False),
    _e("alert_shock", "alert", "ring", "open", "bolt", "gold",
       blush=False),
    _e("alert_warn", "alert", "wide", "zigzag", "triangle", "orange",
       blush=False),
    _e("alert_scan", "alert", "narrow", "flat", "radar", "red",
       gaze=(-12, 0), blush=False),
    _e("alert_battery", "alert", "half", "frown", "battery", "orange",
       blush=False),
    # --- moving (8) ---
    _e("move_forward", "moving", "pill", "smile", "speed", "cyan",
       gaze=(0, -6)),
    _e("move_fast", "moving", "gt_lt", "grin", "speed", "orange", bounce=2),
    _e("move_turn_left", "moving", "pill", "tiny_o", "arrow_l", "cyan",
       gaze=(-14, 0)),
    _e("move_turn_right", "moving", "pill", "tiny_o", "arrow_r", "cyan",
       gaze=(14, 0)),
    _e("move_explore", "moving", "wide", "smile", "compass", "green",
       gaze=(8, -8)),
    _e("move_patrol", "moving", "narrow", "flat", "radar", "violet"),
    _e("move_rocket", "moving", "star", "open", "rocket", "orange",
       bounce=3),
    _e("move_wheel", "moving", "ring", "grin", "wheel", "cyan", bounce=1),
    # --- speaking (6): mouth overridden by volume lips live ---
    _e("speak_chat", "speaking", "pill", "open", "speech", "cyan"),
    _e("speak_sing", "speaking", "arc_happy", "open", "music", "violet",
       bounce=2),
    _e("speak_story", "speaking", "wide", "open", "stars", "gold",
       gaze=(8, -6)),
    _e("speak_whisper", "speaking", "half", "tiny_o", "speech", "pink",
       gaze=(-8, 4)),
    _e("speak_cheer", "speaking", "gt_lt", "open", "sparkles", "orange",
       bounce=3),
    _e("speak_listen", "speaking", "pill", "smile", "sound", "green",
       gaze=(12, 0)),
    # --- seasonal (8): generic, original icons ---
    _e("season_spring", "seasonal", "arc_happy", "cat", "flower",
       "pink", bounce=2),
    _e("season_summer", "seasonal", "wink_l", "grin", "sun", "gold"),
    _e("season_rain", "seasonal", "half", "flat", "rain", "cyan",
       gaze=(0, -8)),
    _e("season_autumn", "seasonal", "pill", "smile", "leaf", "orange"),
    _e("season_snow", "seasonal", "wide", "open", "snow", "white"),
    _e("season_winter", "seasonal", "arc_happy", "cat", "snowman", "cyan"),
    _e("season_birthday", "seasonal", "star", "open", "cake", "pink",
       bounce=4),
    _e("season_fireworks", "seasonal", "wide", "grin", "fireworks",
       "violet", gaze=(0, -12)),
    # --- icons (10): generic status pictograms ---
    _e("icon_wifi", "icons", "pill", "smile", "wifi", "green"),
    _e("icon_battery_full", "icons", "arc_happy", "grin", "battery",
       "green"),
    _e("icon_charging", "icons", "closed", "smile", "bolt", "gold"),
    _e("icon_camera", "icons", "ring", "tiny_o", "camera", "cyan"),
    _e("icon_fish", "icons", "dot", "cat", "fish", "cyan", gaze=(-10, 0)),
    _e("icon_paw", "icons", "arc_happy", "cat", "paw", "orange"),
    _e("icon_heart_pulse", "icons", "heart", "smile", "pulse", "red"),
    _e("icon_check", "icons", "arc_happy", "grin", "check", "green",
       bounce=2),
    _e("icon_clock", "icons", "pill", "flat", "clock", "violet",
       gaze=(0, -10)),
    _e("icon_gear", "icons", "ring", "smile", "gear", "gold"),
)

BY_NAME = {e.name: e for e in EXPRESSIONS}

_POOLS = {
    "IDLE": ("idle", "happy", "love", "seasonal", "icons"),
    "EXCITED": ("happy", "love"),
    "SLEEPY": ("sleepy",),
    "THINKING": ("thinking",),
    "CONFUSED": ("confused",),
    "MOVING": ("moving",),
    "SPEAKING": ("speaking", "happy"),
}
ROTATE_S = 6.0


def expression_pool(label: str):
    cats = _POOLS.get(label, ("idle",))
    return [e for e in EXPRESSIONS if e.category in cats]


def pick_expression(label: str, now: float, seed: int = 7):
    """Deterministic rotation: seeded shuffle, one per ROTATE_S slot.

    ALERT/ERROR return None — the core face interrupts instead.
    """
    if label in ("ALERT", "ERROR"):
        return None
    pool = expression_pool(label)
    order = list(pool)
    key = seed * 1000003 + sum(label.encode())
    random.Random(key).shuffle(order)
    return order[int(now // ROTATE_S) % len(order)]


# --- drawing -----------------------------------------------------------

def _heart(draw, cx, cy, r, colour):
    draw.ellipse([cx - r, cy - r // 2, cx, cy + r // 2], fill=colour)
    draw.ellipse([cx, cy - r // 2, cx + r, cy + r // 2], fill=colour)
    draw.polygon([(cx - r + 2, cy), (cx + r - 2, cy), (cx, cy + r + 4)],
                 fill=colour)


def _star(draw, cx, cy, r, colour):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = r if i % 2 == 0 else r // 2
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    draw.polygon(pts, fill=colour)


def _eye(draw, kind, cx, cy, w, h, accent, blink):
    if blink and kind not in ("arc_sleepy", "closed"):
        # Clear eyelid line for every eye shape (heart/star/spiral/
        # brows included), held BLINK_CLOSED so polls sample it.
        draw.line([cx - w // 2 - 4, cy, cx + w // 2 + 4, cy],
                  fill=EYE, width=7)
        return
    if kind == "pill":
        draw.rounded_rectangle([cx - w // 2, cy - h // 2, cx + w // 2,
                                cy + h // 2], radius=w // 2, fill=EYE)
    elif kind == "wide":
        draw.rounded_rectangle([cx - w // 2 - 4, cy - h // 2 - 7,
                                cx + w // 2 + 4, cy + h // 2 + 7],
                               radius=w // 2, fill=EYE)
    elif kind == "narrow":
        draw.rounded_rectangle([cx - w // 2, cy - h // 4, cx + w // 2,
                                cy + h // 4], radius=h // 4, fill=EYE)
    elif kind == "half":
        draw.pieslice([cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2],
                      0, 180, fill=EYE)
        draw.line([cx - w // 2, cy, cx + w // 2, cy], fill=EYE, width=4)
    elif kind == "arc_happy":
        draw.arc([cx - w // 2 - 6, cy - w // 3, cx + w // 2 + 6,
                  cy + w // 3], 180, 360, fill=EYE, width=7)
    elif kind in ("arc_sleepy", "closed"):
        draw.arc([cx - w // 2 - 4, cy - w // 3, cx + w // 2 + 4,
                  cy + w // 3], 20, 160, fill=EYE, width=7)
    elif kind == "heart":
        _heart(draw, cx, cy - 4, w // 2, ACCENTS["pink"])
    elif kind == "star":
        _star(draw, cx, cy, w // 2 + 4, ACCENTS["gold"])
    elif kind == "ring":
        draw.ellipse([cx - w // 2, cy - w // 2, cx + w // 2, cy + w // 2],
                     outline=EYE, width=6)
        draw.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=accent)
    elif kind == "dot":
        draw.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=EYE)
    elif kind == "spiral":
        for r in (16, 10, 5):
            draw.arc([cx - r, cy - r, cx + r, cy + r], 0, 300,
                     fill=EYE, width=3)
    elif kind == "gt_lt":
        pass  # drawn per-side in render (needs sign)
    elif kind == "brows":
        draw.rounded_rectangle([cx - w // 2, cy - h // 2, cx + w // 2,
                                cy + h // 2], radius=w // 2, fill=EYE)
        draw.line([cx - w // 2, cy - h // 2 - 12, cx + w // 2,
                   cy - h // 2 - 18], fill=accent, width=5)
    else:  # wink/asym handled per-side; default pill
        draw.rounded_rectangle([cx - w // 2, cy - h // 2, cx + w // 2,
                                cy + h // 2], radius=w // 2, fill=EYE)


def _mouth(draw, kind, cx, my, accent, now):
    if kind == "smile":
        draw.arc([cx - 13, my - 9, cx + 13, my + 11], 20, 160,
                 fill=EYE, width=4)
    elif kind == "grin":
        draw.pieslice([cx - 16, my - 14, cx + 16, my + 16], 0, 180,
                      fill=EYE)
    elif kind == "open":
        draw.ellipse([cx - 12, my - 13, cx + 12, my + 13], fill=EYE)
    elif kind == "tiny_o":
        draw.ellipse([cx - 6, my - 7, cx + 6, my + 7], outline=EYE,
                     width=4)
    elif kind == "yawn":
        draw.ellipse([cx - 9, my - 12, cx + 9, my + 12], outline=EYE,
                     width=4)
    elif kind == "cat":
        draw.arc([cx - 14, my - 8, cx, my + 8], 20, 160, fill=EYE, width=4)
        draw.arc([cx, my - 8, cx + 14, my + 8], 20, 160, fill=EYE, width=4)
    elif kind == "tongue":
        draw.arc([cx - 13, my - 9, cx + 13, my + 11], 20, 160,
                 fill=EYE, width=4)
        draw.rounded_rectangle([cx - 6, my + 4, cx + 6, my + 20],
                               radius=6, fill=ACCENTS["pink"])
    elif kind == "kiss":
        draw.ellipse([cx - 5, my - 6, cx + 5, my + 6], fill=ACCENTS["pink"])
        draw.line([cx + 5, my, cx + 12, my - 4], fill=ACCENTS["pink"],
                  width=3)
    elif kind == "flat":
        draw.line([cx - 11, my, cx + 11, my], fill=EYE, width=4)
    elif kind == "frown":
        draw.arc([cx - 13, my - 2, cx + 13, my + 18], 200, 340,
                 fill=EYE, width=4)
    elif kind == "wavy":
        pts = [(cx - 16 + i, my + (3 if (i // 5) % 2 else -3))
               for i in range(0, 33, 5)]
        draw.line(pts, fill=EYE, width=4)
    elif kind == "zigzag":
        pts = [(cx - 16 + i * 8, my + (5 if i % 2 else -5))
               for i in range(5)]
        draw.line(pts, fill=accent, width=4)


def _prop(draw, kind, cx, cy, gap, eye_w, eye_h, accent, now):
    """Small original pictogram(s) beside/above the face, bobbing."""
    if kind == "none":
        return
    bob = int(3 * math.sin(now * 3.0))
    lx, rx = cx - gap - eye_w - 8, cx + gap + eye_w + 8
    ty = cy - eye_h // 2 + bob
    if kind in ("sparkles", "stars"):
        for px, py in ((lx, ty), (rx, ty + 10)):
            if kind == "stars":
                _star(draw, px, py, 9, accent)
            else:
                draw.line([px - 7, py, px + 7, py], fill=accent, width=3)
                draw.line([px, py - 7, px, py + 7], fill=accent, width=3)
    elif kind in ("heart", "hearts"):
        _heart(draw, rx, ty, 11, ACCENTS["pink"])
        if kind == "hearts":
            _heart(draw, lx, ty + 14, 8, ACCENTS["pink"])
            _heart(draw, rx - 6, ty - 24, 7, accent)
    elif kind == "music":
        for px, py in ((rx, ty), (lx, ty + 16)):
            draw.ellipse([px - 6, py + 6, px + 4, py + 14], fill=accent)
            draw.line([px + 4, py + 8, px + 4, py - 12], fill=accent,
                       width=3)
            draw.line([px + 4, py - 12, px + 12, py - 8], fill=accent,
                       width=3)
    elif kind == "moon":
        draw.ellipse([rx - 11, ty - 11, rx + 11, ty + 11],
                     fill=ACCENTS["gold"])
        draw.ellipse([rx - 3, ty - 14, rx + 14, ty + 8], fill=BG)
    elif kind == "sun":
        draw.ellipse([rx - 10, ty - 10, rx + 10, ty + 10],
                     fill=ACCENTS["gold"])
        for i in range(8):
            a = i * math.pi / 4 + now * 0.4
            draw.line([rx + 13 * math.cos(a), ty + 13 * math.sin(a),
                       rx + 19 * math.cos(a), ty + 19 * math.sin(a)],
                      fill=ACCENTS["gold"], width=3)
    elif kind == "zzz":
        for i, r in enumerate((5, 8, 11)):
            px, py = rx + i * 4, ty - i * 16
            draw.line([px - r, py - r, px + r, py - r], fill=accent, width=3)
            draw.line([px + r, py - r, px - r, py + r], fill=accent, width=3)
            draw.line([px - r, py + r, px + r, py + r], fill=accent, width=3)
    elif kind == "bubbles":
        for i, r in enumerate((4, 7, 10)):
            px = rx - 8 + i * 13
            py = ty - i * 13
            draw.ellipse([px - r, py - r, px + r, py + r],
                         outline=accent, width=3)
    elif kind == "question":
        draw.arc([rx - 8, ty - 10, rx + 8, ty + 6], 270, 90,
                 fill=accent, width=4)
        draw.ellipse([rx - 2, ty + 10, rx + 2, ty + 14], fill=accent)
    elif kind == "exclaim":
        for px in (lx, rx):
            draw.line([px, ty - 12, px, ty + 6], fill=accent, width=5)
            draw.ellipse([px - 3, ty + 11, px + 3, ty + 17], fill=accent)
    elif kind == "sweat":
        for px, py in ((lx, ty), (rx, ty + 8)):
            draw.polygon([(px, py - 12), (px - 7, py + 6), (px + 7, py + 6)],
                         fill=accent)
            draw.ellipse([px - 7, py, px + 7, py + 12], fill=accent)
    elif kind == "steam":
        for px in (lx, rx):
            pts = [(px + int(4 * math.sin(now * 4 + i)), ty + 14 - i * 7)
                   for i in range(4)]
            draw.line(pts, fill=accent, width=3)
    elif kind == "flower":
        for i in range(5):
            a = i * 2 * math.pi / 5
            px, py = rx + 9 * math.cos(a), ty + 9 * math.sin(a)
            draw.ellipse([px - 7, py - 7, px + 7, py + 7],
                         fill=ACCENTS["pink"])
        draw.ellipse([rx - 5, ty - 5, rx + 5, ty + 5],
                     fill=ACCENTS["gold"])
    elif kind == "leaf":
        draw.pieslice([rx - 12, ty - 14, rx + 12, ty + 14], 300, 140,
                      fill=ACCENTS["green"])
        draw.line([rx - 8, ty + 10, rx + 8, ty - 10],
                  fill=ACCENTS["green"], width=3)
    elif kind == "paw":
        draw.ellipse([rx - 9, ty, rx + 9, ty + 14], fill=accent)
        for dx in (-12, -4, 4, 12):
            draw.ellipse([rx + dx - 4, ty - 12, rx + dx + 4, ty - 2],
                         fill=accent)
    elif kind == "butterfly":
        flap = 4 + int(3 * abs(math.sin(now * 6)))
        for s in (-1, 1):
            draw.ellipse([rx + s * flap - 10, ty - 12, rx + s * flap + 4,
                           ty + 2], fill=accent)
            draw.ellipse([rx + s * flap - 8, ty, rx + s * flap + 3,
                           ty + 11], fill=ACCENTS["violet"])
        draw.line([rx, ty - 10, rx, ty + 12], fill=EYE, width=3)
    elif kind == "balloon":
        draw.ellipse([rx - 13, ty - 26, rx + 13, ty + 4], fill=accent)
        draw.line([rx, ty + 4, rx - 4, ty + 22], fill=EYE, width=2)
    elif kind == "gear":
        for i in range(8):
            a = i * math.pi / 4 + now * 0.8
            draw.line([rx + 9 * math.cos(a), ty + 9 * math.sin(a),
                       rx + 15 * math.cos(a), ty + 15 * math.sin(a)],
                      fill=accent, width=5)
        draw.ellipse([rx - 10, ty - 10, rx + 10, ty + 10],
                     outline=accent, width=4)
    elif kind == "bulb":
        draw.ellipse([rx - 11, ty - 16, rx + 11, ty + 6],
                     fill=ACCENTS["gold"])
        draw.rectangle([rx - 5, ty + 6, rx + 5, ty + 13], fill=EYE)
        for i in range(5):
            a = math.pi + i * math.pi / 4
            draw.line([rx + 15 * math.cos(a), ty - 5 + 15 * math.sin(a),
                       rx + 20 * math.cos(a), ty - 5 + 20 * math.sin(a)],
                      fill=ACCENTS["gold"], width=3)
    elif kind == "numbers":
        for i in range(3):
            px = rx - 14 + i * 14
            draw.rectangle([px - 5, ty - 8, px + 5, ty + 8],
                           outline=accent, width=2)
            draw.line([px - 3, ty, px + 3, ty], fill=accent, width=2)
    elif kind == "check":
        draw.line([rx - 12, ty, rx - 3, ty + 10], fill=accent, width=5)
        draw.line([rx - 3, ty + 10, rx + 13, ty - 12], fill=accent, width=5)
    elif kind == "magnify":
        draw.ellipse([rx - 13, ty - 13, rx + 7, ty + 7], outline=accent,
                     width=4)
        draw.line([rx + 4, ty + 4, rx + 15, ty + 15], fill=accent, width=5)
    elif kind == "clock":
        draw.ellipse([rx - 13, ty - 13, rx + 13, ty + 13], outline=accent,
                     width=4)
        draw.line([rx, ty, rx, ty - 9], fill=EYE, width=3)
        a = now * 1.5
        draw.line([rx, ty, rx + 8 * math.sin(a), ty - 8 * math.cos(a)],
                  fill=accent, width=3)
    elif kind == "bolt":
        draw.polygon([(rx + 3, ty - 18), (rx - 9, ty + 2), (rx - 1, ty + 2),
                      (rx - 4, ty + 18), (rx + 10, ty - 3), (rx + 1, ty - 3)],
                     fill=ACCENTS["gold"])
    elif kind == "triangle":
        draw.polygon([(rx, ty - 16), (rx - 15, ty + 12), (rx + 15, ty + 12)],
                     outline=accent, width=4)
        draw.line([rx, ty - 5, rx, ty + 4], fill=accent, width=4)
        draw.ellipse([rx - 2, ty + 7, rx + 2, ty + 11], fill=accent)
    elif kind == "radar":
        for r in (6, 12, 18):
            draw.arc([rx - r, ty - r, rx + r, ty + r], 200, 340,
                     fill=accent, width=3)
        a = now * 2.0
        draw.line([rx, ty, rx + 17 * math.cos(a), ty + 17 * math.sin(a)],
                  fill=accent, width=3)
    elif kind == "battery":
        draw.rectangle([rx - 16, ty - 9, rx + 12, ty + 9], outline=accent,
                       width=3)
        draw.rectangle([rx + 12, ty - 4, rx + 17, ty + 4], fill=accent)
        fill_w = 8 + int(16 * (0.5 + 0.5 * math.sin(now * 2)))
        draw.rectangle([rx - 13, ty - 6, rx - 13 + fill_w, ty + 6],
                       fill=accent)
    elif kind == "speed":
        for i in range(3):
            py = cy - 20 + i * 20
            off = int((now * 60 + i * 17) % 24)
            draw.line([lx - 16 + off // 2, py, lx + 2 + off // 2, py],
                       fill=accent, width=4)
    elif kind in ("arrow_l", "arrow_r"):
        s = -1 if kind == "arrow_l" else 1
        px = lx if s < 0 else rx
        draw.line([px - s * 14, ty, px + s * 10, ty], fill=accent, width=5)
        draw.polygon([(px + s * 16, ty), (px + s * 4, ty - 9),
                      (px + s * 4, ty + 9)], fill=accent)
    elif kind == "compass":
        draw.ellipse([rx - 14, ty - 14, rx + 14, ty + 14], outline=accent,
                     width=3)
        a = math.sin(now * 0.9)
        draw.polygon([(rx + 11 * math.sin(a), ty - 11 * math.cos(a)),
                      (rx - 4, ty + 4), (rx + 4, ty + 4)], fill=accent)
    elif kind == "rocket":
        draw.polygon([(rx, ty - 22), (rx - 9, ty + 6), (rx + 9, ty + 6)],
                     fill=EYE)
        draw.ellipse([rx - 4, ty - 12, rx + 4, ty - 4], fill=accent)
        draw.polygon([(rx - 6, ty + 8), (rx + 6, ty + 8), (rx, ty + 20)],
                     fill=ACCENTS["orange"])
    elif kind == "wheel":
        draw.ellipse([rx - 14, ty - 14, rx + 14, ty + 14], outline=accent,
                     width=4)
        for i in range(3):
            a = i * math.pi / 3 + now * 3
            draw.line([rx - 12 * math.cos(a), ty - 12 * math.sin(a),
                       rx + 12 * math.cos(a), ty + 12 * math.sin(a)],
                      fill=accent, width=3)
    elif kind == "speech":
        draw.rounded_rectangle([rx - 16, ty - 13, rx + 16, ty + 9],
                               radius=8, outline=accent, width=3)
        draw.polygon([(rx - 8, ty + 9), (rx - 2, ty + 9), (rx - 10, ty + 18)],
                     fill=accent)
        for i in range(3):
            draw.ellipse([rx - 10 + i * 9, ty - 3, rx - 5 + i * 9, ty + 2],
                         fill=accent)
    elif kind == "sound":
        for r in (7, 13, 19):
            draw.arc([rx - r, ty - r, rx + r, ty + r], 300, 60,
                     fill=accent, width=3)
    elif kind == "rain":
        draw.ellipse([rx - 16, ty - 16, rx + 2, ty + 2], fill=EYE)
        draw.ellipse([rx - 4, ty - 20, rx + 16, ty + 2], fill=EYE)
        for i in range(3):
            px = rx - 10 + i * 10
            off = int((now * 40 + i * 9) % 14)
            draw.line([px, ty + 6 + off, px - 3, ty + 14 + off],
                      fill=accent, width=3)
    elif kind == "snow":
        for px, py in ((lx, ty), (rx, ty + 8), (rx - 4, ty - 22)):
            for i in range(3):
                a = i * math.pi / 3
                draw.line([px - 8 * math.cos(a), py - 8 * math.sin(a),
                           px + 8 * math.cos(a), py + 8 * math.sin(a)],
                          fill=EYE, width=3)
    elif kind == "snowman":
        draw.ellipse([rx - 9, ty - 20, rx + 9, ty - 2], fill=EYE)
        draw.ellipse([rx - 13, ty - 2, rx + 13, ty + 22], fill=EYE)
        draw.ellipse([rx - 4, ty - 14, rx - 1, ty - 11], fill=BG)
        draw.ellipse([rx + 2, ty - 14, rx + 5, ty - 11], fill=BG)
    elif kind == "cake":
        draw.rectangle([rx - 16, ty, rx + 16, ty + 16], fill=accent)
        draw.rectangle([rx - 12, ty - 10, rx + 12, ty], fill=EYE)
        for dx in (-8, 0, 8):
            draw.line([rx + dx, ty - 10, rx + dx, ty - 18], fill=EYE,
                      width=3)
            draw.ellipse([rx + dx - 3, ty - 24, rx + dx + 3, ty - 17],
                         fill=ACCENTS["gold"])
    elif kind == "fireworks":
        for px, py, col in ((lx, ty, accent), (rx, ty - 6, ACCENTS["gold"])):
            for i in range(8):
                a = i * math.pi / 4
                r1 = 6 + int(4 * abs(math.sin(now * 3)))
                draw.line([px + r1 * math.cos(a), py + r1 * math.sin(a),
                           px + (r1 + 8) * math.cos(a),
                           py + (r1 + 8) * math.sin(a)], fill=col, width=3)
    elif kind == "wifi":
        for r in (8, 15, 22):
            draw.arc([rx - r, ty + 12 - r, rx + r, ty + 12 + r], 220, 320,
                     fill=accent, width=4)
        draw.ellipse([rx - 3, ty + 9, rx + 3, ty + 15], fill=accent)
    elif kind == "camera":
        draw.rounded_rectangle([rx - 17, ty - 11, rx + 17, ty + 13],
                               radius=4, outline=accent, width=3)
        draw.ellipse([rx - 8, ty - 7, rx + 8, ty + 9], outline=EYE, width=3)
        draw.rectangle([rx - 6, ty - 16, rx + 6, ty - 11], fill=accent)
    elif kind == "fish":
        draw.ellipse([rx - 16, ty - 8, rx + 8, ty + 8], fill=accent)
        draw.polygon([(rx + 8, ty), (rx + 18, ty - 9), (rx + 18, ty + 9)],
                     fill=accent)
        draw.ellipse([rx - 11, ty - 3, rx - 7, ty + 1], fill=BG)
    elif kind == "pulse":
        pts = [(rx - 20, ty), (rx - 10, ty), (rx - 5, ty - 12),
               (rx + 1, ty + 10), (rx + 6, ty), (rx + 20, ty)]
        draw.line(pts, fill=accent, width=4)


def render_expression(expr: Expression, width: int = 280, height: int = 240,
                      now: float = 0.0, mouth_open: float | None = None,
                      speaking: bool = False, y_offset: int = 0):
    """Render one named expression; speaking mouth overrides its mouth."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    accent = ACCENTS[expr.accent]
    cx, cy = width // 2, height // 2 - height // 12 + y_offset
    if expr.bounce:
        cy += int(expr.bounce * math.sin(now * 7.0))
    gap = max(34, width // 6)
    eye_w, eye_h = max(26, width // 8), max(44, height // 4)
    my = cy + height // 4
    blink = is_blinking(now)
    gx, gy = expr.gaze
    if expr.category == "idle" and expr.gaze == (0, 0):
        gx = int(6 * math.sin(now * 0.7))
        gy = int(4 * math.sin(now * 0.5))

    draw.arc([cx - width // 3, cy - height // 2, cx + width // 3,
              cy + height // 6], 180, 360, fill=HELMET, width=4)
    if expr.blush:
        for sign in (-1, 1):
            bx = cx + sign * (gap + eye_w)
            for i in range(3):
                draw.line([bx - 12 + i * 9, my + 1, bx - 4 + i * 9, my - 11],
                          fill=BLUSH, width=3)
    _prop(draw, expr.prop, cx, cy, gap, eye_w, eye_h, accent, now)

    for sign in (-1, 1):
        ex, ey = cx + sign * gap + gx, cy + gy
        kind = expr.eye
        if blink and kind in ("wink_l", "wink_r", "gt_lt"):
            draw.line([ex - eye_w // 2 - 4, ey, ex + eye_w // 2 + 4, ey],
                      fill=EYE, width=7)
        elif kind == "wink_l" and sign < 0 or kind == "wink_r" and sign > 0:
            draw.arc([ex - eye_w // 2 - 4, ey - eye_w // 3,
                      ex + eye_w // 2 + 4, ey + eye_w // 3], 20, 160,
                     fill=EYE, width=7)
        elif kind in ("wink_l", "wink_r"):
            _eye(draw, "pill", ex, ey, eye_w, eye_h, accent, blink)
        elif kind == "asym":
            if sign < 0:
                _eye(draw, "pill", ex, ey - 6, eye_w, eye_h, accent, blink)
            else:
                _eye(draw, "pill", ex, ey + 8, eye_w, eye_h * 2 // 3,
                     accent, blink)
        elif kind == "gt_lt":  # > < squeezed happy eyes
            r = eye_w // 2
            draw.line([ex - sign * r, ey - r, ex + sign * r, ey],
                      fill=EYE, width=7)
            draw.line([ex + sign * r, ey, ex - sign * r, ey + r],
                      fill=EYE, width=7)
        else:
            _eye(draw, kind, ex, ey, eye_w, eye_h, accent, blink)

    if speaking:
        if mouth_open is None:
            open_h = 3 + 9 * abs(math.sin(now * 7.0))
        else:
            open_h = 2.0 + 20.0 * min(1.0, max(0.0, mouth_open * 2.2))
        draw.ellipse([cx - 14, my - open_h, cx + 14, my + open_h], fill=EYE)
    else:
        _mouth(draw, expr.mouth, cx, my, accent, now)
    return img
