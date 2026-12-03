"""Пульс — компактный автокликер для Windows."""
import ctypes as C
import math
import sys

import native as n
from controls import Chord, Engine, Mouse, Settings, key_code, valid_delay, valid_rate
from graphics import Art, colorref
from interface import (FIELD_Y, HEIGHT, MODES, REGIONS, THEMES, TRACK_LEFT,
                       TRACK_RIGHT, WIDTH, draw, number)

CLASS = "PulseClick.Main.1"
STYLE = 0x00CA0000  # Caption, system menu, minimize. Size follows monitor DPI.
WM_TOGGLE, WM_BOUND, WM_PREVIEW, WM_ENGINE_ERROR = range(0x8001, 0x8005)


class App:
    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.chord = Chord(self.settings.binding)
        self.active = self.dirty = self.keyboard_focus = False
        self.hover = self.pressed = self.drag = self.editing = self.focus = None
        self.tracking_mouse = False
        self.hwnd = self.edit = self.hook = self.brush = self.font = None
        self.dc = self.bmp = self.old_bmp = None
        self.surface_size = (0, 0)
        self.notice = ""
        self.last_normal = self.settings.rate if self.settings.rate != 1000 else 20
        self.range_low, self.range_high = min(1., self.settings.rate), max(1000., self.settings.rate)
        self.delay_high = max(1000., self.settings.delay_ms)
        self.scale = 1
        self.art = Art()
        self.proc = n.PROC(self.window_proc)
        self.key_proc = n.HOOK(self.on_key)
        self.arrow, self.hand = n.LoadCursor(None, 32512), n.LoadCursor(None, 32649)

    def create(self):
        icon = n.api(n.user, "LoadImageW", n.P, n.P, n.P, n.U, n.I, n.I, n.U)(
            n.instance, 1, 1, 0, 0, 0x8040)
        klass = n.WindowClass(0, self.proc, 0, 0, n.instance, icon, self.arrow, None, None, CLASS)
        n.require(n.RegisterClass(C.byref(klass)))
        self.hwnd = n.require(n.CreateWindow(0, CLASS, "Пульс · Автокликер", STYLE, -2147483648,
                              0, WIDTH, HEIGHT, None, None, n.instance, None))
        self.edit = n.require(n.CreateWindow(0, "EDIT", "", 0x40000000 | 0x80 | 2, 0, 0, 1, 1,
                                            self.hwnd, 101, n.instance, None))
        n.SendMessage(self.edit, 0xC5, 32, 0)
        self.resize(n.GetDpi(self.hwnd))
        self.appearance()
        self.engine = Engine(Mouse(self.hwnd), lambda: n.PostMessage(self.hwnd, WM_ENGINE_ERROR, 0, 0))
        self.hook = n.SetHook(13, self.key_proc, n.instance, 0)
        if not self.hook:
            self.notice = "Глобальная клавиша недоступна. Используйте кнопку «Начать»."

    def resize(self, dpi, position=None):
        self.scale = dpi / 96
        rect = n.W.RECT(0, 0, round(WIDTH*self.scale), round(HEIGHT*self.scale))
        n.AdjustRect(C.byref(rect), STYLE, False, 0, dpi)
        x, y = position if position else (0, 0)
        n.SetWindowPos(self.hwnd, None, x, y, rect.right-rect.left, rect.bottom-rect.top,
                       0x14 | (0 if position else 2))
        old = self.font
        self.font = n.CreateFont(-round(14*self.scale), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        n.SendMessage(self.edit, 0x30, self.font, 0)
        if old:
            n.DeleteObj(old)
        if self.editing:
            self.position_edit()
        self.redraw()

    def appearance(self):
        if self.brush:
            n.DeleteObj(self.brush)
        self.brush = n.SolidBrush(colorref(THEMES[self.settings.theme].bg))
        try:
            dwm = C.WinDLL("dwmapi")
            attribute = n.api(dwm, "DwmSetWindowAttribute", n.I, n.P, n.D, n.P, n.D)
            dark = n.B(self.settings.theme == "ink")
            attribute(self.hwnd, 20, C.byref(dark), C.sizeof(dark))
            caption = n.D(colorref(THEMES[self.settings.theme].bg))
            attribute(self.hwnd, 35, C.byref(caption), C.sizeof(caption))
        except OSError:
            pass

    def redraw(self):
        n.Invalidate(self.hwnd, None, False)

    def saved_later(self):
        self.dirty = True
        n.SetTimer(self.hwnd, 1, 400, None)

    def save(self):
        n.KillTimer(self.hwnd, 1)
        if self.dirty:
            try:
                self.settings.save()
                self.dirty = False
            except OSError:
                self.message("Не удалось сохранить настройки в профиле Windows.")

    def message(self, text):
        self.notice = text
        n.SetTimer(self.hwnd, 2, 4500, None)
        self.redraw()

    def update_engine(self):
        self.engine.set(self.active, self.settings.rate, self.settings.delay_ms, self.settings.mode)

    def set_active(self, active):
        self.active = active
        n.SetWindowText(self.hwnd, "Пульс · Работает" if active else "Пульс · Автокликер")
        self.update_engine()

    def set_timing(self, which, value):
        if value == getattr(self.settings, which):
            return
        setattr(self.settings, which, value)
        if which == "rate":
            self.range_low = min(self.range_low, value)
            self.range_high = max(self.range_high, value)
            if value != 1000:
                self.last_normal = value
        else:
            self.delay_high = max(self.delay_high, value)
        if self.active:
            self.update_engine()
        self.saved_later()
        self.redraw()

    def slider_bounds(self, which):
        if which == "rate":
            return self.range_low, self.range_high
        return 0., self.delay_high

    def slide(self, x):
        which = self.drag.removesuffix("_slider")
        t = min(1., max(0., (x-TRACK_LEFT)/(TRACK_RIGHT-TRACK_LEFT)))
        lo, hi = self.slider_bounds(which)
        if t == 0 or t == 1:
            value = lo if t == 0 else hi
        else:
            if which == "rate":
                value = math.exp(math.log(lo) + t * (math.log(hi) - math.log(lo)))
            else:
                value = math.expm1(t * math.log1p(hi))
            value = round(value) if value >= 1 else float(f"{value:.2g}")
        self.set_timing(which, min(hi, max(lo, value)))

    def position_edit(self):
        s = self.scale
        n.SetWindowPos(self.edit, None, round(250*s), round((FIELD_Y[self.editing]+5)*s),
                       round(82*s), round(21*s), 0x14)

    def begin_edit(self, name):
        self.editing = name
        value = getattr(self.settings, name)
        self.edit_original = number(value)
        n.SetWindowText(self.edit, self.edit_original)
        self.position_edit()
        n.ShowWindow(self.edit, 5)
        n.SetFocus(self.edit)
        n.SendMessage(self.edit, 0xB1, 0, -1)
        self.redraw()

    def finish_edit(self, commit=True):
        if not self.editing:
            return True
        which, self.editing = self.editing, None
        buf = C.create_unicode_buffer(40)
        n.GetWindowText(self.edit, buf, len(buf))
        n.ShowWindow(self.edit, 0)
        self.redraw()
        if not commit or buf.value == self.edit_original:
            return True
        raw = buf.value.strip().replace(",", ".")
        try:
            value = float(raw)
            valid = valid_rate if which == "rate" else valid_delay
            if not valid(value):
                raise ValueError
        except ValueError:
            self.message("Введите скорость больше 0." if which == "rate"
                         else "Введите задержку от 0 мс.")
            return False
        self.set_timing(which, value)
        return True

    def action(self, key):
        if not key:
            return
        if self.chord.recording and key != "binding":
            self.chord.recording = False
        if key in MODES:
            self.settings.mode = key
            if self.active:
                self.update_engine()
        elif key in THEMES:
            self.settings.theme = key
            self.appearance()
        elif key == "turbo":
            self.set_timing("rate", self.last_normal if self.settings.rate == 1000 else 1000.)
        elif key == "binding":
            if self.chord.recording:
                self.chord.recording = False
            elif self.hook:
                if self.active:
                    self.set_active(False)
                self.chord.record()
                self.message("Нажмите и отпустите сочетание. Повторный щелчок — отмена.")
            else:
                self.message("Не удалось подключить горячую клавишу Windows.")
        elif key == "start":
            self.set_active(not self.active)
        elif key.endswith("_field"):
            self.begin_edit(key.removesuffix("_field"))
        if key in MODES or key in THEMES:
            self.saved_later()
        self.redraw()

    def on_key(self, code, param, pointer):
        if code == 0 and param in (0x100, 0x101, 0x104, 0x105):
            event = C.cast(pointer, C.POINTER(n.KeyEvent)).contents
            extended = bool(event.flags & 1)
            key = key_code(event.vk, event.scan, extended)
            physical = (event.scan, extended, event.vk if not event.scan or key == 0x21D else 0)
            swallow, action = self.chord.feed(physical, key, param in (0x100, 0x104), bool(self.editing))
            if action:
                n.PostMessage(self.hwnd, {"toggle": WM_TOGGLE, "bound": WM_BOUND,
                                         "preview": WM_PREVIEW}[action], 0, 0)
            if swallow:
                return 1
        return n.NextHook(None, code, param, pointer)

    def clean_surface(self):
        if self.dc:
            n.Select(self.dc, self.old_bmp)
            n.DeleteObj(self.bmp)
            n.DeleteDC(self.dc)
            self.dc = None

    def paint(self, target):
        rect = n.W.RECT()
        n.GetClientRect(self.hwnd, C.byref(rect))
        w, h = rect.right, rect.bottom
        if not w or not h:
            return
        if (w, h) != self.surface_size:
            self.clean_surface()
            self.dc = n.CreateMemDC(target)
            self.bmp = n.CreateBitmap(target, w, h)
            self.old_bmp = n.Select(self.dc, self.bmp)
            self.surface_size = w, h
        self.art.begin(self.dc, self.scale)
        try:
            draw(self, self.art)
        finally:
            self.art.end()
        n.BitBlt(target, 0, 0, w, h, self.dc, 0, 0, 0x00CC0020)

    def hit(self, point):
        x = C.c_short(point & 0xFFFF).value / self.scale
        y = C.c_short((point >> 16) & 0xFFFF).value / self.scale
        for key, (a, b, w, h) in REGIONS.items():
            if a <= x <= a+w and b <= y <= b+h:
                return x, key
        return x, None

    def tab(self, reverse):
        order = list(REGIONS)
        index = order.index(self.focus) if self.focus in order else (0 if reverse else -1)
        self.focus = order[(index + (-1 if reverse else 1)) % len(order)]
        self.keyboard_focus = True
        self.redraw()

    def window_proc(self, hwnd, msg, wp, lp):
        if not self.hwnd:
            return n.DefWindowProc(hwnd, msg, wp, lp)
        if msg == 0xF:
            ps = n.Paint()
            dc = n.BeginPaint(hwnd, C.byref(ps))
            try:
                self.paint(dc)
            finally:
                n.EndPaint(hwnd, C.byref(ps))
            return 0
        if msg == 0x318:  # WM_PRINTCLIENT
            self.paint(wp)
            return 0
        if msg == 0x14:
            return 1
        if msg == 0x200:
            x, key = self.hit(lp)
            if not self.tracking_mouse:
                track = n.MouseTracking(C.sizeof(n.MouseTracking), 2, hwnd, 0)
                self.tracking_mouse = bool(n.TrackMouse(C.byref(track)))
            if self.drag:
                self.slide(x)
            if self.hover != key:
                self.hover = key
                self.redraw()
            n.SetCursor(self.hand if key or self.drag else self.arrow)
            return 0
        if msg == 0x2A3:
            self.tracking_mouse = False
            self.hover = None
            self.redraw()
            return 0
        if msg == 0x201:
            x, key = self.hit(lp)
            if not self.finish_edit():
                return 0
            n.SetFocus(hwnd)
            self.keyboard_focus = False
            self.focus = self.pressed = key
            if key:
                n.SetCapture(hwnd)
            if key and key.endswith("_slider"):
                self.drag = key
                self.slide(x)
            self.redraw()
            return 0
        if msg == 0x202:
            x, key = self.hit(lp)
            activate = key and key == self.pressed and not self.drag
            self.pressed = self.drag = None
            n.ReleaseCapture()
            if activate:
                self.action(key)
            self.redraw()
            return 0
        if msg == 0x215:
            self.drag = self.pressed = None
            self.redraw()
            return 0
        if msg == 0x111 and wp >> 16 == 0x200 and lp == self.edit:
            self.finish_edit()
            return 0
        if msg == 0x133 and lp == self.edit:
            p = THEMES[self.settings.theme]
            n.SetTextColor(wp, colorref(p.text))
            n.SetBkColor(wp, colorref(p.bg))
            return self.brush
        if msg == 0x1C and not wp:
            if self.chord.recording:
                self.chord.recording = False
                self.notice = ""
            self.hover = None
            self.redraw()
        if msg == 0x2E0:
            rect = C.cast(lp, C.POINTER(n.W.RECT)).contents
            self.resize(wp & 0xFFFF, (rect.left, rect.top))
            return 0
        if msg == WM_BOUND:
            self.settings.binding = self.chord.binding
            self.notice = ""
            self.saved_later()
            self.redraw()
            return 0
        if msg == WM_PREVIEW:
            self.redraw()
            return 0
        if msg == WM_TOGGLE:
            self.action("start")
            return 0
        if msg == WM_ENGINE_ERROR:
            self.set_active(False)
            self.message("Windows не смогла отправить клик в это окно.")
            return 0
        if msg == 0x113:
            if wp == 1:
                self.save()
            elif wp == 2:
                self.notice = ""
                n.KillTimer(hwnd, 2)
                self.redraw()
            return 0
        if msg == 0x10:
            self.finish_edit()
            self.save()
        if msg == 0x2:
            if self.hook:
                n.Unhook(self.hook)
            self.engine.close()
            self.clean_surface()
            n.DeleteObj(self.font)
            n.DeleteObj(self.brush)
            self.art.dispose()
            n.PostQuit(0)
            return 0
        return n.DefWindowProc(hwnd, msg, wp, lp)

    def local_key(self, msg):
        if msg.message != 0x100 or msg.hWnd not in (self.hwnd, self.edit):
            return False
        key = msg.wParam
        if key == 9:
            reverse = bool(n.user.GetKeyState(0x10) & 0x8000)
            self.finish_edit()
            n.SetFocus(self.hwnd)
            self.tab(reverse)
            return True
        if self.editing and key in (13, 27):
            self.finish_edit(key == 13)
            n.SetFocus(self.hwnd)
            return True
        if self.editing or not self.focus:
            return False
        if key in (13, 32):
            self.action(self.focus)
            return True
        if self.focus.endswith("_slider") and key in (37, 38, 39, 40):
            delta = 1 if key in (38, 39) else -1
            which = self.focus.removesuffix("_slider")
            value = getattr(self.settings, which)
            lo, hi = self.slider_bounds(which)
            step = 1 if value >= 1 or which == "delay_ms" else value/10
            value = min(hi, max(lo, value + delta * step))
            self.set_timing(which, value)
            return True
        return False

    def run(self):
        self.create()
        n.ShowWindow(self.hwnd, 5)
        msg = n.W.MSG()
        while (result := n.GetMessage(C.byref(msg), None, 0, 0)) > 0:
            if not self.local_key(msg):
                n.Translate(C.byref(msg))
                n.Dispatch(C.byref(msg))
        return 1 if result < 0 else 0


def main():
    n.api(n.user, "SetProcessDpiAwarenessContext", n.B, n.P)(-4)
    mutex = n.require(n.api(n.kernel, "CreateMutexW", n.P, n.P, n.B, n.W.LPCWSTR)(
        None, False, "Local\\PulseClick.App.1"))
    try:
        if C.get_last_error() == 183:
            other = n.api(n.user, "FindWindowW", n.P, n.W.LPCWSTR, n.W.LPCWSTR)(CLASS, None)
            if other:
                n.ShowWindow(other, 9)
                n.api(n.user, "SetForegroundWindow", n.B, n.P)(other)
            return 0
        return App().run()
    finally:
        n.CloseHandle(mutex)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        n.MsgBox(None, str(exc), "Пульс · Ошибка запуска", 0x10)
        raise
