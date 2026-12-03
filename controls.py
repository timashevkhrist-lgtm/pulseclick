import ctypes as C
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time

import native as n

ALT, CTRL, SHIFT, WIN = 0x401, 0x402, 0x403, 0x404
DEFAULT_KEYS = (ALT, 0x2C)
MODIFIERS = {0x10: SHIFT, 0xA0: SHIFT, 0xA1: SHIFT, 0x11: CTRL, 0xA2: CTRL,
             0xA3: CTRL, 0x12: ALT, 0xA4: ALT, 0xA5: ALT, 0x5B: WIN, 0x5C: WIN}
MOD_NAMES = {CTRL: "Ctrl", ALT: "Alt", SHIFT: "Shift", WIN: "Win"}
NAMES = dict(MOD_NAMES)
for first, row in [(0x02, "1234567890"), (0x10, "QWERTYUIOP"), (0x1E, "ASDFGHJKL"),
                   (0x2C, "ZXCVBNM")]:
    NAMES.update({first + i: ch for i, ch in enumerate(row)})
NAMES.update({0x01: "Esc", 0x0F: "Tab", 0x1C: "Enter", 0x39: "Space",
              0x3A: "Caps Lock", 0x0E: "Backspace", 0x21D: "Pause"})
NAMES.update({0x3B+i: f"F{i+1}" for i in range(10)})
NAMES.update({0x57: "F11", 0x58: "F12"})


def key_code(vk, scan, extended):
    if vk == 0x13:  # Pause and Num Lock share a scan code on some keyboards.
        return 0x21D
    return MODIFIERS.get(vk, (scan | (0x100 if extended else 0)) if scan else 0x800 + vk)


def key_name(code):
    if code in NAMES:
        return NAMES[code]
    buf = C.create_unicode_buffer(80)
    if code <= 0x1FF and n.GetKeyName(code << 16, buf, len(buf)):
        return buf.value
    return f"Key {code:X}"


def chord_text(binding):
    return " + ".join(key_name(k) for k in binding)


class Chord:
    """Track physical keys. Auto-repeat and releases never retrigger a chord."""
    def __init__(self, binding):
        self.binding = tuple(binding)
        self.down = {}
        self.swallowed = set()
        self.recording = False
        self.seen = []

    def record(self):
        self.recording = True
        self.seen.clear()
        self.down.clear()

    def feed(self, physical, key, pressed, editing=False):
        if not pressed:
            swallow = physical in self.swallowed
            self.swallowed.discard(physical)
            self.down.pop(physical, None)
            if self.recording and self.seen and not self.down:
                self.binding = tuple(k for k in MOD_NAMES if k in self.seen) + tuple(
                    k for k in self.seen if k not in MOD_NAMES)
                self.recording = False
                return swallow, "bound"
            return swallow, None
        if physical in self.down:
            return physical in self.swallowed, None
        if self.recording:
            self.down[physical] = key
            self.swallowed.add(physical)
            if key not in self.seen:
                self.seen.append(key)
            return True, "preview"
        if key not in self.binding and key not in MOD_NAMES:
            return False, None
        before = set(self.down.values())
        self.down[physical] = key
        if editing or key not in self.binding or key in before:
            return False, None
        held = set(self.down.values())
        needed = set(self.binding)
        extra = held - needed
        if needed <= held and (not extra or extra == {SHIFT} and any(
                NAMES.get(k, "").isascii() and len(NAMES.get(k, "")) == 1
                and NAMES[k].isalpha() for k in needed)):
            self.swallowed.add(physical)
            return True, "toggle"
        return False, None


def valid_rate(value):
    try:
        value = float(value)
        return value > 0 and math.isfinite(value) and math.isfinite(1000 / value)
    except (ValueError, TypeError, OverflowError):
        return False


def valid_delay(value):
    try:
        value = float(value)
        return value >= 0 and math.isfinite(value)
    except (ValueError, TypeError, OverflowError):
        return False


class Settings:
    def __init__(self):
        self.path = Path(os.environ["LOCALAPPDATA"]) / "PulseClick" / "settings.json"
        self.rate, self.mode, self.theme, self.binding = 20.0, "left", "paper", DEFAULT_KEYS
        self.delay_ms = 0.0
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return
            if valid_rate(data.get("rate")):
                self.rate = float(data["rate"])
            if valid_delay(data.get("delay_ms")):
                self.delay_ms = float(data["delay_ms"])
            if data.get("mode") in ("left", "right", "both"):
                self.mode = data["mode"]
            if data.get("theme") in ("paper", "ink", "petal", "rose"):
                self.theme = data["theme"]
            keys = data.get("binding")
            if isinstance(keys, list) and keys and all(type(k) is int and
                    (1 <= k <= 0x1FF or k in MOD_NAMES or k == 0x21D or 0x800 <= k <= 0x8FF)
                    for k in keys) and len(set(keys)) == len(keys):
                self.binding = tuple(keys)
        except (OSError, ValueError):
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = dict(rate=self.rate, delay_ms=self.delay_ms, mode=self.mode, theme=self.theme,
                    binding=self.binding)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                dir=self.path.parent, suffix=".tmp", delete=False) as out:
            tmp = Path(out.name)
            try:
                json.dump(data, out, ensure_ascii=False)
            except BaseException:
                out.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)


class Mouse:
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.point = n.W.POINT()
        self.packets = {}
        for mode, flags in {"left": (2, 4), "right": (8, 16), "both": (10, 20)}.items():
            self.packets[mode] = (n.Input * 128)(*[
                n.Input(0, n.MouseInput(0, 0, 0, flags[i % 2], 0, 0)) for i in range(128)])

    def __call__(self, mode, count):
        # Leave our own controls available for a physical click on Stop.
        if not n.GetCursorPos(C.byref(self.point)):
            return True
        target = n.WindowFromPoint(self.point)
        if not target or n.GetAncestor(target, 2) == self.hwnd:
            return True
        packet = self.packets[mode]
        sent = n.SendInput(count * 2, packet, C.sizeof(n.Input))
        if sent % 2:
            n.SendInput(1, C.cast(C.byref(packet, C.sizeof(n.Input)), C.POINTER(n.Input)),
                        C.sizeof(n.Input))
        return sent == count * 2


class Engine:
    """A sleeping timer worker. A settings change or stop interrupts any delay."""
    def __init__(self, emit, on_error):
        self.emit, self.on_error = emit, on_error
        self.wake = n.require(n.CreateEvent(None, False, False, None))
        self.timer = n.CreateTimer(None, None, 2, 0x100002) or n.CreateTimer(None, None, 0, 0x100002)
        n.require(self.timer)
        self.handles = (n.P * 2)(self.wake, self.timer)
        self.lock = threading.Lock()
        self.active, self.closed, self.restart = False, False, False
        self.rate, self.delay_ms, self.mode = 20.0, 0.0, "left"
        self.worker = threading.Thread(target=self._run, name="Pulse timer", daemon=True)
        self.worker.start()

    def set(self, active, rate, delay_ms, mode):
        with self.lock:
            if active and not self.active:
                self.restart = True
            self.active, self.rate, self.delay_ms, self.mode = active, rate, delay_ms, mode
        n.SetEvent(self.wake)

    def close(self):
        with self.lock:
            self.closed, self.active = True, False
        n.SetEvent(self.wake)
        self.worker.join()
        n.CloseHandle(self.timer)
        n.CloseHandle(self.wake)

    def _run(self):
        last_tick = None
        fraction = 0.0
        wait_count = 1
        due = C.c_longlong()
        while True:
            signal = n.Wait(wait_count, self.handles, False, 0xFFFFFFFF)
            with self.lock:
                if self.closed:
                    return
                if not self.active:
                    wait_count = 1
                    continue
                now = time.perf_counter()
                if signal == 0:
                    fraction = 0.0
                if self.restart:
                    last_tick = None
                    self.restart = False
                cadence = max(0.001, 1.0 / self.rate + self.delay_ms / 1000)
                deadline = now if last_tick is None else last_tick + cadence
                if now >= deadline:
                    fraction += 1.0 if self.delay_ms else min(64.0, max(1.0, self.rate / 1000))
                    count = int(fraction)
                    fraction -= count
                    if not self.emit(self.mode, count):
                        self.active = False
                        self.on_error()
                        wait_count = 1
                        continue
                    # Preserve the delay after the actual emission, even if a wakeup ran late.
                    last_tick = now if self.delay_ms or deadline + cadence <= now else deadline
                    deadline = last_tick + cadence
                remaining = min(86400.0, max(0.00001, deadline - time.perf_counter()))
                due.value = -max(1, round(remaining * 10_000_000))
                if not n.ArmTimer(self.timer, C.byref(due), 0, None, None, False):
                    self.active = False
                    self.on_error()
                    wait_count = 1
                else:
                    wait_count = 2
