from gerber_ocr.view_input import (
    apply_overlay_xy,
    decode_wm_mousewheel_wparam,
    event_canvas_xy,
    event_overlay_xy,
    event_wheel_parts,
    field_int,
    wheel_notches,
    wheel_zoom_factor,
)


def test_wheel_notches_windows_and_x11():
    assert wheel_notches(120, 0) == 1.0
    assert wheel_notches(-120, 0) == -1.0
    assert wheel_notches(0, 4) == 1.0
    assert wheel_notches(0, 5) == -1.0
    assert wheel_notches(0, 0) == 0.0
    assert abs(wheel_notches(30, 0) - 0.25) < 1e-9
    assert wheel_notches(1200, 0) == 4.0
    assert wheel_notches(-1200, 0) == -4.0


def test_wheel_zoom_factor_is_exponential_not_binary():
    assert abs(wheel_zoom_factor(120, 0) - 1.12) < 1e-9
    assert abs(wheel_zoom_factor(-120, 0) - 1 / 1.12) < 1e-9
    assert abs(wheel_zoom_factor(0, 4) - 1.12) < 1e-9
    assert abs(wheel_zoom_factor(0, 5) - 1 / 1.12) < 1e-9
    small = wheel_zoom_factor(30, 0)
    assert 1.0 < small < 1.12
    assert wheel_zoom_factor(0, 0) == 1.0


class _FakeEvt:
    def __init__(self, x=0, y=0, num=0):
        self.x = x
        self.y = y
        self.num = num


class _FakeCanvas:
    def __init__(self, pointer, origin, size):
        self._pointer = pointer
        self._origin = origin
        self._size = size

    def winfo_pointerx(self):
        return self._pointer[0]

    def winfo_pointery(self):
        return self._pointer[1]

    def winfo_rootx(self):
        return self._origin[0]

    def winfo_rooty(self):
        return self._origin[1]

    def winfo_width(self):
        return self._size[0]

    def winfo_height(self):
        return self._size[1]


def test_event_xy_uses_pointer_for_mousewheel_on_canvas():
    cv = _FakeCanvas((150, 220), (100, 80), (800, 600))
    evt = _FakeEvt(x=9, y=9, num=0)
    assert event_canvas_xy(cv, evt) == (50, 140)


def test_event_xy_keeps_button4_widget_coords():
    cv = _FakeCanvas((150, 220), (100, 80), (800, 600))
    evt = _FakeEvt(x=40, y=60, num=4)
    assert event_canvas_xy(cv, evt) == (40, 60)


def test_event_xy_falls_back_when_pointer_off_canvas():
    cv = _FakeCanvas((10, 20), (100, 80), (800, 600))
    evt = _FakeEvt(x=33, y=44, num=0)
    assert event_canvas_xy(cv, evt) == (33, 44)


def test_event_overlay_xy_uses_x_root_not_widget_xy():
    cv = _FakeCanvas((999, 999), (100, 80), (800, 600))
    evt = _FakeEvt(x=1, y=2, num=0)
    evt.x_root = 100 + 240
    evt.y_root = 80 + 150
    assert event_overlay_xy(cv, evt) == (240, 150)
    apply_overlay_xy(cv, evt)
    assert (evt.x, evt.y) == (240, 150)


def test_event_overlay_xy_falls_back_without_x_root():
    cv = _FakeCanvas((999, 999), (100, 80), (800, 600))
    evt = _FakeEvt(x=33, y=44, num=0)
    assert event_overlay_xy(cv, evt) == (33, 44)


def test_event_overlay_xy_qq_x_root_is_missing():
    cv = _FakeCanvas((999, 999), (100, 80), (800, 600))
    evt = _FakeEvt(x=33, y=44, num=0)
    evt.x_root = "??"
    evt.y_root = "??"
    assert event_overlay_xy(cv, evt) == (33, 44)


class _FakeHair:
    def winfo_x(self):
        return 0

    def winfo_y(self):
        return 10


def test_event_overlay_xy_hair_without_root_uses_pointer():
    cv = _FakeCanvas((150, 220), (100, 80), (800, 600))
    evt = _FakeEvt(x=1, y=2, num=0)
    evt.x_root = "??"
    evt.y_root = "??"
    evt.widget = _FakeHair()
    assert event_overlay_xy(cv, evt) == (50, 140)


def test_button4_ignores_leftover_delta():
    assert wheel_notches(120, 4) == 1.0
    assert abs(wheel_zoom_factor(120, 4) - 1.12) < 1e-9


def test_tk_mousewheel_num_qq_is_not_a_crash():
    """Real <MouseWheel> sets num to the string '??' (Tk 8.4.2+)."""
    assert field_int("??") == 0
    assert field_int(None) == 0
    assert event_wheel_parts(_FakeEvt(x=1, y=2, num="??")) == (0, 0)

    class _Wheel:
        delta = 120
        num = "??"

    assert event_wheel_parts(_Wheel()) == (120, 0)
    assert wheel_notches(120, "??") == 1.0
    assert abs(wheel_zoom_factor(120, "??") - 1.12) < 1e-9
    assert abs(wheel_zoom_factor(-120, "??") - 1 / 1.12) < 1e-9
    cv = _FakeCanvas((150, 220), (100, 80), (800, 600))
    assert event_canvas_xy(cv, _FakeEvt(x=9, y=9, num="??")) == (50, 140)


def test_wm_mousewheel_wparam_matches_sendinput():
    # mouseData 120 → wParam hiword 120; -120 is signed 16-bit 0xFF88
    assert decode_wm_mousewheel_wparam(120 << 16) == 120
    assert decode_wm_mousewheel_wparam(((-120) & 0xFFFF) << 16) == -120
    assert decode_wm_mousewheel_wparam(0xFF880000) == -120
    assert decode_wm_mousewheel_wparam(0) == 0
