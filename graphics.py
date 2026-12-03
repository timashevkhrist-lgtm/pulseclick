"""DPI-scaled, antialiased drawing through Windows GDI+. SVG paths remain vector."""
import ctypes as C
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import native as n

P, I, F, U = n.P, n.I, C.c_float, C.c_uint32
gdip = C.WinDLL("gdiplus")


def gd(name, *args):
    return n.api(gdip, "Gdip" + name, I, *args)


class Startup(C.Structure):
    _fields_ = [("version", U), ("callback", P), ("no_thread", I), ("no_codecs", I)]


class Rect(C.Structure):
    _fields_ = [(name, F) for name in ("x", "y", "w", "h")]


start = n.api(gdip, "GdiplusStartup", I, C.POINTER(n.WP), C.POINTER(Startup), P)
shutdown = n.api(gdip, "GdiplusShutdown", None, n.WP)
pp = C.POINTER(P)
new_graphics = gd("CreateFromHDC", P, pp)
del_graphics = gd("DeleteGraphics", P)
smoothing = gd("SetSmoothingMode", P, I)
text_hint = gd("SetTextRenderingHint", P, I)
scale_world = gd("ScaleWorldTransform", P, F, F, I)
translate_world = gd("TranslateWorldTransform", P, F, F, I)
save_world = gd("SaveGraphics", P, C.POINTER(U))
restore_world = gd("RestoreGraphics", P, U)
clear = gd("GraphicsClear", P, U)
brush = gd("CreateSolidFill", U, pp)
del_brush = gd("DeleteBrush", P)
pen = gd("CreatePen1", U, F, I, pp)
del_pen = gd("DeletePen", P)
line_caps = gd("SetPenLineCap197819", P, I, I, I)
line_join = gd("SetPenLineJoin", P, I)
new_path = gd("CreatePath", I, pp)
del_path = gd("DeletePath", P)
figure = gd("StartPathFigure", P)
close = gd("ClosePathFigure", P)
arc = gd("AddPathArc", P, F, F, F, F, F, F)
line = gd("AddPathLine", P, F, F, F, F)
curve = gd("AddPathBezier", P, F, F, F, F, F, F, F, F)
fill_path = gd("FillPath", P, P, P)
draw_path = gd("DrawPath", P, P, P)
ellipse = gd("FillEllipse", P, P, F, F, F, F)
font_family = gd("CreateFontFamilyFromName", n.W.LPCWSTR, P, pp)
del_family = gd("DeleteFontFamily", P)
font = gd("CreateFont", P, F, I, I, pp)
del_font = gd("DeleteFont", P)
new_format = gd("CreateStringFormat", I, I, pp)
del_format = gd("DeleteStringFormat", P)
align = gd("SetStringFormatAlign", P, I)
valign = gd("SetStringFormatLineAlign", P, I)
trimming = gd("SetStringFormatTrimming", P, I)
draw_string = gd("DrawString", P, n.W.LPCWSTR, I, P, C.POINTER(Rect), P, P)


def color(value):
    return 0xFF000000 | int(value, 16)


def colorref(value):
    b = bytes.fromhex(value)
    return int.from_bytes(b, "little")


def blend(a, b, weight):
    return "".join(f"{round(x + (y-x)*weight):02x}" for x, y in zip(
        bytes.fromhex(a), bytes.fromhex(b)))


def make_svg_path(d):
    path = P()
    new_path(0, C.byref(path))
    tokens = iter(re.findall(r"[MLCZ]|-?(?:\d*\.\d+|\d+)", d))
    for op in tokens:
        if op == "M":
            figure(path)
            pos = float(next(tokens)), float(next(tokens))
        elif op == "L":
            dest = float(next(tokens)), float(next(tokens))
            line(path, *pos, *dest)
            pos = dest
        elif op == "C":
            coords = [float(next(tokens)) for _ in range(6)]
            curve(path, *pos, *coords)
            pos = coords[-2:]
        elif op == "Z":
            close(path)
        else:
            raise ValueError(f"Unknown SVG command {op}")
    return path


class Art:
    def __init__(self):
        self.token = n.WP()
        if start(C.byref(self.token), C.byref(Startup(1, None, 0, 0)), None):
            raise RuntimeError("Windows GDI+ недоступен")
        self.family = P()
        font_family("Segoe UI", None, C.byref(self.family))
        self.fonts, self.brushes, self.pens, self.formats = {}, {}, {}, {}
        self.icons = {}
        tree = ET.parse(Path(__file__).parent / "assets" / "icons.svg")
        for symbol in tree.getroot():
            self.icons[symbol.attrib["id"]] = [(make_svg_path(el.attrib["d"]),
                    el.get("fill") == "currentColor") for el in symbol]
        self.g = P()

    def begin(self, hdc, dpi_scale):
        new_graphics(hdc, C.byref(self.g))
        smoothing(self.g, 4)
        text_hint(self.g, 5)
        scale_world(self.g, dpi_scale, dpi_scale, 0)

    def end(self):
        del_graphics(self.g)

    def ink(self, hexcolor):
        if hexcolor not in self.brushes:
            out = P()
            brush(color(hexcolor), C.byref(out))
            self.brushes[hexcolor] = out
        return self.brushes[hexcolor]

    def stroke(self, hexcolor, width):
        key = hexcolor, width
        if key not in self.pens:
            out = P()
            pen(color(hexcolor), width, 2, C.byref(out))
            line_caps(out, 2, 2, 0)
            line_join(out, 2)
            self.pens[key] = out
        return self.pens[key]

    def box(self, x, y, w, h, r, fill, border=None):
        path = P()
        new_path(0, C.byref(path))
        d = min(r * 2, w, h)
        for px, py, angle in [(x, y, 180), (x+w-d, y, 270), (x+w-d, y+h-d, 0), (x, y+h-d, 90)]:
            arc(path, px, py, d, d, angle, 90)
        close(path)
        fill_path(self.g, self.ink(fill), path)
        if border:
            draw_path(self.g, self.stroke(border, 1), path)
        del_path(path)

    def disk(self, x, y, r, fill):
        ellipse(self.g, self.ink(fill), x-r, y-r, 2*r, 2*r)

    def text(self, value, x, y, w, h, size, fill, bold=False, alignment=0):
        key = size, bold
        if key not in self.fonts:
            out = P()
            font(self.family, size, int(bold), 2, C.byref(out))
            self.fonts[key] = out
        if alignment not in self.formats:
            fmt = P()
            new_format(0x1000, 0, C.byref(fmt))  # NoWrap
            align(fmt, alignment)
            valign(fmt, 1)
            trimming(fmt, 3)  # EllipsisCharacter
            self.formats[alignment] = fmt
        draw_string(self.g, value, -1, self.fonts[key], C.byref(Rect(x, y, w, h)),
                    self.formats[alignment], self.ink(fill))

    def icon(self, name, x, y, size, fill):
        saved = U()
        save_world(self.g, C.byref(saved))
        translate_world(self.g, x, y, 0)
        scale_world(self.g, size/24, size/24, 0)
        for path, solid in self.icons[name]:
            if solid:
                fill_path(self.g, self.ink(fill), path)
            else:
                draw_path(self.g, self.stroke(fill, 2.1 if name == "pulse" else 1.7), path)
        restore_world(self.g, saved)

    def dispose(self):
        for cache, delete in [(self.brushes, del_brush), (self.pens, del_pen),
                              (self.fonts, del_font), (self.formats, del_format)]:
            for value in cache.values():
                delete(value)
        for shapes in self.icons.values():
            for path, _ in shapes:
                del_path(path)
        del_family(self.family)
        shutdown(self.token)
