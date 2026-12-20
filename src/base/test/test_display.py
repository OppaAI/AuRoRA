"""Tests for the SPI status display: status model, layout, SPI shim."""
import pytest

from base.display_core import (BLINK_CLOSED, C_ALERT, C_IDLE,
                               RobotStatus, format_display_status,
                               format_footer, format_rows, is_blinking,
                               mouth_open_height, render_face,
                               render_status)
from base.face_expressions import (EXPRESSIONS, pick_expression,
                                   render_expression)


def test_state_idle_by_default():
    assert RobotStatus().state() == ("IDLE", C_IDLE)


def test_error_wins_over_everything():
    status = RobotStatus(error="motor fault", obstacle_m=0.1,
                         speaking=True, moving=True)
    assert status.state()[0] == "ERROR"


def test_close_obstacle_is_alert():
    assert RobotStatus(obstacle_m=0.2).state()[0] == "ALERT"
    assert RobotStatus(obstacle_m=2.0).state()[0] == "IDLE"


def test_stale_obstacle_is_not_alert():
    status = RobotStatus(obstacle_m=0.2, obstacle_stale=True)
    assert status.state()[0] == "IDLE"


def test_alert_error_faces_animate():
    # Core ALERT/ERROR ignored `now`: identical frame every render
    # (static face while an obstacle stayed close).
    pytest.importorskip("PIL")
    for status in (RobotStatus(obstacle_m=0.2),
                   RobotStatus(error="boom")):
        frames = {render_face(status, width=280, height=240,
                              now=t).tobytes()
                  for t in (0.0, 0.3, 0.6, 1.0)}
        assert len(frames) >= 3, status.state()


def test_busy_states():
    assert RobotStatus(moving=True).state()[0] == "MOVING"
    assert RobotStatus(speaking=True).state()[0] == "SPEAKING"
    assert RobotStatus(thinking=True).state()[0] == "THINKING"
    assert RobotStatus(mission_state="searching").state()[0] == "SEARCHING"


def test_rows_report_obstacle_and_sensors():
    rows = dict(format_rows(RobotStatus(obstacle_m=1.234,
                                        sensors_fresh=False)))
    assert rows["Obstacle"] == "1.23 m"
    assert rows["Sensors"] == "STALE"
    rows = dict(format_rows(RobotStatus(sensors_fresh=True)))
    assert rows["Sensors"] == "OK"
    assert rows["Obstacle"] == "clear"


def test_rows_report_pantilt_and_person():
    rows = dict(format_rows(RobotStatus(pan_deg=12.4, tilt_deg=-3.1,
                                        person="worker")))
    assert rows["Pan/Tilt"] == "+12 / -3"
    assert rows["Person"] == "worker"


def test_long_text_is_clipped():
    rows = dict(format_rows(RobotStatus(heard="x" * 200)))
    assert len(rows["Heard"]) == 26
    assert rows["Heard"].endswith("…")


def test_footer_format():
    footer = format_footer(RobotStatus(uptime_s=3661, clock="01:02:03"))
    assert footer == "01:02:03   up 1h01m"


def test_render_produces_panel_sized_image():
    pytest.importorskip("PIL")
    image = render_status(RobotStatus(sensors_fresh=True))
    assert image.size == (240, 280)
    assert image.getpixel((120, 4)) == C_IDLE
    assert render_status(RobotStatus(error="boom")).getpixel((120, 4)) == C_ALERT


def test_panel_geometry_is_the_waveshare_1in5():
    pytest.importorskip("spidev")
    from base.waveshare_lcd import WaveshareLCD15
    assert WaveshareLCD15.width == 240
    assert WaveshareLCD15.height == 280


def test_spi_shim_reports_missing_device():
    from base.display_spi import SpiDev, SpiError
    with pytest.raises(SpiError):
        SpiDev(0, 99)


def _face_status(label):
    return {
        "IDLE": RobotStatus(),
        "EXCITED": RobotStatus(person="master"),
        "CONFUSED": RobotStatus(heard="what?"),
        "MOVING": RobotStatus(moving=True),
        "SPEAKING": RobotStatus(speaking=True),
        "THINKING": RobotStatus(thinking=True),
        "SLEEPY": RobotStatus(uptime_s=999),
        "ALERT": RobotStatus(obstacle_m=0.2),
        "ERROR": RobotStatus(error="boom"),
    }[label]


def test_face_renders_every_state_non_blank():
    pytest.importorskip("PIL")
    for label in ("IDLE", "EXCITED", "CONFUSED", "MOVING", "SPEAKING",
                  "THINKING", "SLEEPY", "ALERT", "ERROR"):
        image = render_face(_face_status(label), width=280, height=240,
                            now=1.0, mouth_open=0.2)
        assert image.size == (280, 240)
        assert len(set(image.getdata())) > 2, label  # not blank/flat


def test_face_has_no_status_text_clutter():
    pytest.importorskip("PIL")
    # Clean face: corners stay black (old face drew AuRoRA/state/clock).
    image = render_face(RobotStatus(), width=280, height=240, now=1.0)
    for corner in ((4, 4), (275, 4), (4, 235), (275, 235)):
        assert image.getpixel(corner) == (0, 0, 0)


def test_mouth_height_monotonic_with_volume():
    heights = [mouth_open_height(v) for v in (0.0, 0.05, 0.1, 0.2, 0.45)]
    assert heights == sorted(heights)
    assert heights[0] < heights[-1]
    assert mouth_open_height(0.0) <= 3  # silence: nearly closed


def test_speaking_mouth_opens_with_volume():
    pytest.importorskip("PIL")
    quiet = render_face(RobotStatus(speaking=True), width=280, height=240,
                        now=1.0, mouth_open=0.0)
    loud = render_face(RobotStatus(speaking=True), width=280, height=240,
                       now=1.0, mouth_open=0.4)
    assert quiet.tobytes() != loud.tobytes()


def test_blink_frame_differs_from_open_eyes():
    pytest.importorskip("PIL")
    open_eyes = render_face(RobotStatus(), width=280, height=240, now=1.0)
    blinking = render_face(RobotStatus(), width=280, height=240, now=0.05)
    assert open_eyes.tobytes() != blinking.tobytes()


def test_blink_held_across_webui_poll_cadence():
    # WebUI /face.jpg polls at 5fps (200ms): the old 0.14s blink fell
    # between polls and was never seen.  Closed must exceed one poll
    # interval so at least one sampled frame shows it.
    assert BLINK_CLOSED > 0.2
    assert is_blinking(0.0) and is_blinking(0.2)
    assert not is_blinking(1.0)
    # Any poll phase catches a blink within one period.
    for phase in (0.0, 0.07, 0.13, 0.19):
        samples = [phase + 0.2 * i for i in range(20)]
        assert any(is_blinking(t) for t in samples), phase


def test_blink_visible_in_alert_error_and_expression():
    pytest.importorskip("PIL")
    for status in (RobotStatus(obstacle_m=0.2),
                   RobotStatus(error="boom"),
                   RobotStatus(person="master"),
                   RobotStatus(heard="what?")):
        open_eyes = render_face(status, width=280, height=240, now=1.0)
        blinking = render_face(status, width=280, height=240, now=0.1)
        assert open_eyes.tobytes() != blinking.tobytes(), status.state()
    expr = EXPRESSIONS[0]
    open_eyes = render_expression(expr, width=280, height=240, now=1.0)
    blinking = render_expression(expr, width=280, height=240, now=0.1)
    assert open_eyes.tobytes() != blinking.tobytes()


def test_expression_library_at_least_80_distinct():
    pytest.importorskip("PIL")
    assert len(EXPRESSIONS) >= 80
    assert len({e.name for e in EXPRESSIONS}) == len(EXPRESSIONS)
    hashes = set()
    for expr in EXPRESSIONS:
        image = render_expression(expr, width=280, height=240, now=1.3)
        assert len(set(image.getdata())) > 2, expr.name
        hashes.add(hash(image.tobytes()))
    assert len(hashes) == len(EXPRESSIONS)  # no trivial duplicates


def test_expression_scheduler_deterministic_and_core_priority():
    first = [pick_expression("IDLE", t).name for t in range(0, 120, 6)]
    again = [pick_expression("IDLE", t).name for t in range(0, 120, 6)]
    assert first == again
    assert len(set(first)) > 10  # idle really rotates
    assert pick_expression("ALERT", 0) is None   # core interrupts
    assert pick_expression("ERROR", 0) is None
    assert pick_expression("SLEEPY", 0).category == "sleepy"
    assert pick_expression("THINKING", 0).category == "thinking"


def test_speaking_lips_override_expression_mouth():
    pytest.importorskip("PIL")
    expr = pick_expression("SPEAKING", 0)
    quiet = render_expression(expr, 280, 240, now=1.0, mouth_open=0.0,
                              speaking=True)
    loud = render_expression(expr, 280, 240, now=1.0, mouth_open=0.4,
                             speaking=True)
    assert quiet.tobytes() != loud.tobytes()


def _ink_centroid_y(image):
    # Exclude the helmet arc: it is clipped at the panel top either
    # way, so its visible ink does not translate with the face.
    from base.display_core import FACE_HELMET
    px = image.load()
    ys = [y for y in range(image.height) for x in range(image.width)
          if px[x, y] not in ((0, 0, 0), FACE_HELMET)]
    return sum(ys) / len(ys), max(ys)


def test_face_y_offset_shifts_face_down_without_clipping():
    pytest.importorskip("PIL")
    from base.display_core import FACE_Y_OFFSET
    assert FACE_Y_OFFSET == 18  # sat too high on the real panel
    for label in ("IDLE", "ALERT", "ERROR", "SPEAKING"):
        before = render_face(_face_status(label), width=280, height=240,
                             now=1.0, mouth_open=0.4, y_offset=0)
        after = render_face(_face_status(label), width=280, height=240,
                            now=1.0, mouth_open=0.4)
        cy_before, _ = _ink_centroid_y(before)
        cy_after, bottom = _ink_centroid_y(after)
        assert cy_after - cy_before == pytest.approx(FACE_Y_OFFSET,
                                                     abs=1.5), label
        assert bottom < 235, label  # mouth/blush not clipped
    # Every library expression also stays on-panel at the offset.
    for expr in EXPRESSIONS:
        image = render_expression(expr, width=280, height=240, now=1.3,
                                  mouth_open=0.4, speaking=True,
                                  y_offset=FACE_Y_OFFSET)
        _, bottom = _ink_centroid_y(image)
        assert bottom < 235, expr.name


def test_display_status_never_silent_blank():
    ready = format_display_status(True, 42, "IDLE")
    assert ready == "ready frames=42 state=IDLE"
    bad = format_display_status(False, 0, "IDLE",
                                "PermissionError: /dev/spidev0.0", 29.6)
    assert bad.startswith("not-ready frames=0")
    assert "retry_in=30s" in bad
    assert "PermissionError: /dev/spidev0.0" in bad


def test_vendor_lcd_opens_spi_lazily_not_at_import():
    # Importing the vendor layer must not open /dev/spidev0.0 (the
    # old default-arg SpiDev(0,0) ran at class-definition time and
    # defeated display_node's no-spidev fallback).
    import inspect

    from base.vendor_lcdconfig import RaspberryPi
    assert inspect.signature(RaspberryPi.__init__).parameters["spi"].default is None


def test_lcd_init_waits_after_sleep_out_before_display_on(monkeypatch):
    # Regression: vendor Init sent DISPON (0x29) immediately after
    # SLPOUT (0x11) and used 10 ms reset waits; panel stayed black
    # after restart while /display/status showed frames pushing.
    import base.waveshare_lcd as wl

    events = []
    lcd = wl.WaveshareLCD15.__new__(wl.WaveshareLCD15)
    lcd.module_init = lambda: events.append("module_init")
    lcd.reset = lambda: events.append("reset")
    lcd.command = lambda c: events.append(("cmd", c))
    lcd.data = lambda v: events.append(("data", v))
    lcd.bl_DutyCycle = lambda d: events.append(("bl", d))
    monkeypatch.setattr(wl.time, "sleep",
                        lambda s: events.append(("sleep", s)))
    lcd.Init()
    i = events.index(("cmd", 0x11))
    assert events[i + 1][0] == "sleep" and events[i + 1][1] >= 0.12
    assert events[i + 2] == ("cmd", 0x29)
    assert ("bl", 100) in events


def test_lcd_reset_waits_120ms(monkeypatch):
    import base.waveshare_lcd as wl

    sleeps = []
    lcd = wl.WaveshareLCD15.__new__(wl.WaveshareLCD15)
    lcd.RST_PIN = 27

    class FakeGPIO:
        HIGH = 1
        LOW = 0

        @staticmethod
        def output(pin, value):
            pass

    lcd.GPIO = FakeGPIO
    monkeypatch.setattr(wl.time, "sleep", sleeps.append)
    lcd.reset()
    assert sleeps and all(s >= 0.12 for s in sleeps)


def test_reinit_due_self_heal_interval():
    from base.display_core import reinit_due
    assert not reinit_due(100.0, 90.0, 30.0)
    assert reinit_due(120.0, 90.0, 30.0)
    assert reinit_due(200.0, 90.0, 30.0)
    assert not reinit_due(200.0, 90.0, 0.0)   # disabled


def test_spi_writebyte_prefers_writebytes2_cs_held():
    from base.vendor_lcdconfig import RaspberryPi
    calls = []

    class FakeSpi:
        def writebytes(self, data):
            calls.append(("writebytes", len(data)))

        def writebytes2(self, data):
            calls.append(("writebytes2", len(data)))

    lcd = RaspberryPi.__new__(RaspberryPi)
    lcd.SPI = FakeSpi()
    lcd.spi_writebyte([0] * 134400)
    assert calls == [("writebytes2", 134400)]


def test_show_image_one_transfer_dc_high_once():
    # Regression: frame went out as 33 writebytes chunks, CS
    # toggling each time; face deformed then panel went black.
    import numpy as np
    from PIL import Image

    import base.waveshare_lcd as wl
    lcd = wl.WaveshareLCD15.__new__(wl.WaveshareLCD15)
    lcd.np = np
    lcd.DC_PIN = 25

    class FakeGPIO:
        HIGH = 1
        LOW = 0

    lcd.GPIO = FakeGPIO
    events = []
    lcd.SetWindows = lambda *a: events.append(("window", a))
    lcd.digital_write = lambda pin, v: events.append(("dc", pin, v))
    lcd.spi_writebyte = lambda data: events.append(("spi", len(data)))
    lcd.ShowImage(Image.new("RGB", (240, 280), (10, 20, 30)))
    assert events == [("window", (0, 0, 240, 280)),
                      ("dc", 25, 1), ("spi", 240 * 280 * 2)]


def test_module_init_stops_previous_pwm_on_reinit():
    from base.vendor_lcdconfig import RaspberryPi
    events = []

    class FakePWM:
        def __init__(self, pin, freq):
            events.append(("pwm_new", pin, freq))

        def start(self, duty):
            events.append(("pwm_start", duty))

        def stop(self):
            events.append(("pwm_stop",))

    class FakeGPIO:
        OUT = 0

        @staticmethod
        def setup(pin, mode):
            pass

        PWM = FakePWM

    lcd = RaspberryPi.__new__(RaspberryPi)
    lcd.GPIO = FakeGPIO
    lcd.RST_PIN, lcd.DC_PIN, lcd.BL_PIN = 27, 25, 12
    lcd.BL_freq = 1000
    lcd.SPI = None
    lcd.module_init()
    lcd.module_init()          # periodic self-heal re-init
    assert events.count(("pwm_stop",)) == 1
    assert events.count(("pwm_start", 100)) == 2
