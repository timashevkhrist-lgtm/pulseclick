"""Exercise the packaged EXE on a private, never-displayed Windows desktop."""
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import native as n


class StartupInfo(C.Structure):
    _fields_ = [("cb", n.D), ("reserved", n.P), ("desktop", n.W.LPWSTR),
                ("title", n.P)] + [(s, n.D) for s in
                ("x", "y", "w", "h", "xc", "yc", "fill", "flags")] + [
                ("show", n.W.WORD), ("cb_reserved", n.W.WORD), ("reserved2", n.P),
                ("stdin", n.P), ("stdout", n.P), ("stderr", n.P)]


class ProcessInfo(C.Structure):
    _fields_ = [("process", n.P), ("thread", n.P), ("pid", n.D), ("tid", n.D)]


find = n.api(n.user, "FindWindowW", n.P, n.W.LPCWSTR, n.W.LPCWSTR)
find_child = n.api(n.user, "FindWindowExW", n.P, n.P, n.P, n.W.LPCWSTR, n.W.LPCWSTR)
launch = n.api(n.kernel, "CreateProcessW", n.B, n.W.LPCWSTR, n.W.LPWSTR, n.P, n.P,
               n.B, n.D, n.P, n.W.LPCWSTR, C.POINTER(StartupInfo), C.POINTER(ProcessInfo))
wait = n.api(n.kernel, "WaitForSingleObject", n.D, n.P, n.D)
set_desktop = n.api(n.user, "SetThreadDesktop", n.B, n.P)


def click(hwnd, x, y):
    scale = n.GetDpi(hwnd) / 96
    lp = (round(y * scale) << 16) | round(x * scale)
    n.SendMessage(hwnd, 0x201, 1, lp)
    n.SendMessage(hwnd, 0x202, 0, lp)


def read_field(hwnd, editor, which):
    click(hwnd, 310, 185 if which == "rate" else 260)
    buf = C.create_unicode_buffer(40)
    n.SendMessage(editor, 0x0D, len(buf), C.addressof(buf))
    click(hwnd, 90, 83)
    return buf.value


def write_field(hwnd, editor, which, value):
    click(hwnd, 310, 185 if which == "rate" else 260)
    text = C.create_unicode_buffer(value)
    n.SendMessage(editor, 0x0C, 0, C.addressof(text))
    click(hwnd, 90, 83)


def exercise(exe, desktop, tmp, restart):
    si, pi = StartupInfo(), ProcessInfo()
    si.cb, si.desktop = C.sizeof(si), desktop
    n.require(launch(str(exe), None, None, None, False, 0, None, str(tmp), C.byref(si), C.byref(pi)))
    n.CloseHandle(pi.thread)
    hwnd = None
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and wait(pi.process, 20) != 0:
            hwnd = find("PulseClick.Main.1", None)
            if hwnd and find_child(hwnd, None, "EDIT", None):
                break
        assert hwnd and find_child(hwnd, None, "EDIT", None), "Packaged window did not appear"
        editor = find_child(hwnd, None, "EDIT", None)
        def expect(rate, delay):
            values = read_field(hwnd, editor, "rate"), read_field(hwnd, editor, "delay")
            assert values == (rate, delay), f"Expected {(rate, delay)}, got {values}"
        if restart:
            expect("2500", "0,4")
        else:
            click(hwnd, 318, 125)  # Both buttons
            for x in (301, 335, 369):  # Cycle through the other three themes.
                click(hwnd, x, 402)
            expect("20", "0")
            click(hwnd, 370, 293)
            expect("20", "1000")
            click(hwnd, 40, 218)
            expect("1", "1000")
            click(hwnd, 153, 183)  # Turbo
            expect("1000", "1000")
            click(hwnd, 153, 183)
            expect("1", "1000")
            write_field(hwnd, editor, "delay", "0,4")
            expect("1", "0,4")
            write_field(hwnd, editor, "rate", "2500")
            expect("2500", "0,4")
            # Windows denies cursor input on our inactive desktop. Exercise
            # Start/Stop only when the worker cannot click any external window.
            point = n.W.POINT()
            if not n.GetCursorPos(C.byref(point)):
                buf = C.create_unicode_buffer(40)
                click(hwnd, 200, 453)
                n.GetWindowText(hwnd, buf, len(buf))
                assert buf.value.endswith("Работает"), buf.value
                click(hwnd, 200, 453)
                n.GetWindowText(hwnd, buf, len(buf))
                assert buf.value.endswith("Автокликер"), buf.value
                print("Start and Stop passed on the non-input desktop.")
        n.SendMessage(hwnd, 0x10, 0, 0)
        assert wait(pi.process, 5000) == 0, "Process failed to exit"
        hwnd = None
    finally:
        if hwnd:
            n.PostMessage(hwnd, 0x10, 0, 0)
            wait(pi.process, 5000)
        n.CloseHandle(pi.process)


def main():
    desktop = "PulseClick-Test-" + uuid.uuid4().hex
    open_desktop = n.api(n.user, "CreateDesktopW", n.P, n.W.LPCWSTR, n.P, n.P, n.D, n.D, n.P)
    previous = n.api(n.user, "GetThreadDesktop", n.P, n.D)(n.kernel.GetCurrentThreadId())
    handle = n.require(open_desktop(desktop, None, None, 0, 0xF01FF, None))
    try:
        n.require(set_desktop(handle))
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            exe = tmp / "PulseClick.exe"
            shutil.copyfile(ROOT / "release" / exe.name, exe)
            env = {"LOCALAPPDATA": folder, "TEMP": folder, "TMP": folder,
                   "PATH": str(Path(os.environ["SystemRoot"]) / "System32"), "PYTHONPATH": "",
                   "PYTHONHOME": ""}
            with patch.dict(os.environ, env):
                exercise(exe, desktop, tmp, False)
                data = json.loads((tmp / "PulseClick/settings.json").read_text(encoding="utf-8"))
                assert (data["rate"], data["delay_ms"], data["mode"], data["theme"]) == (
                    2500, 0.4, "both", "rose"), data
                exercise(exe, desktop, tmp, True)
            print("Standalone EXE opened twice with system-only PATH. All four themes, Turbo,")
            print("independent sliders and numeric fields, and settings persistence passed.")
    finally:
        set_desktop(previous)
        n.api(n.user, "CloseDesktop", n.B, n.P)(handle)


if __name__ == "__main__":
    main()
