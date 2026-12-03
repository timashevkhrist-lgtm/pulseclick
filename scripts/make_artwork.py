"""Recreate release artwork from real UI rendering. Build-time optional: Pillow."""
import ctypes as C
from pathlib import Path
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import native as n
from graphics import clear, color
from pulseclick import App
from controls import Settings, DEFAULT_KEYS


class Header(C.Structure):
    _fields_ = [("size", n.D), ("width", n.I), ("height", n.I), ("planes", C.c_ushort),
                ("bits", C.c_ushort), ("compression", n.D), ("size_image", n.D),
                ("xppm", n.I), ("yppm", n.I), ("used", n.D), ("important", n.D)]


def render(w, h, painter):
    get_dc = n.api(n.user, "GetDC", n.P, n.P)
    release_dc = n.api(n.user, "ReleaseDC", n.I, n.P, n.P)
    get_bits = n.api(n.gdi, "GetDIBits", n.I, n.P, n.P, n.U, n.U, n.P, n.P, n.U)
    screen = get_dc(None)
    mem = n.CreateMemDC(screen)
    bitmap = n.CreateBitmap(screen, w, h)
    previous = n.Select(mem, bitmap)
    try:
        painter(mem)
        n.Select(mem, previous)
        info = Header(C.sizeof(Header), w, -h, 1, 32)
        pixels = C.create_string_buffer(w*h*4)
        n.require(get_bits(mem, bitmap, 0, h, pixels, C.byref(info), 0))
        return Image.frombytes("RGB", (w, h), pixels.raw, "raw", "BGRX")
    finally:
        n.Select(mem, previous)
        n.DeleteObj(bitmap)
        n.DeleteDC(mem)
        release_dc(None, screen)


def main():
    settings = Settings()
    settings.theme, settings.mode, settings.rate, settings.binding = "paper", "left", 20., DEFAULT_KEYS
    settings.delay_ms = 0.
    app = App(settings)
    app.create()
    try:
        def badge(dc):
            app.art.begin(dc, 1)
            clear(app.art.g, color("30332C"))
            app.art.icon("pulse", 90, 90, 332, "FFFFFF")
            app.art.end()

        icon = render(512, 512, badge).convert("RGBA")
        mask = Image.new("L", icon.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 511, 511), radius=123, fill=255)
        icon.putalpha(mask)
        icon.save(ROOT / "assets" / "pulse.ico",
                  sizes=[(i, i) for i in (16, 20, 24, 32, 40, 48, 64, 128, 256)])

        (ROOT / "docs").mkdir(exist_ok=True)
        app.resize(120)
        for theme in ("paper", "rose"):
            app.settings.theme = theme
            rect = n.W.RECT()
            n.GetClientRect(app.hwnd, C.byref(rect))
            render(rect.right, rect.bottom, app.paint).save(ROOT / "docs" / f"{theme}.png", optimize=True)
    finally:
        n.SendMessage(app.hwnd, 0x10, 0, 0)


if __name__ == "__main__":
    main()
