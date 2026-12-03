import math
from typing import NamedTuple

from graphics import blend, clear, color
from controls import chord_text

WIDTH, HEIGHT = 410, 500


class Palette(NamedTuple):
    name: str
    bg: str
    card: str
    text: str
    muted: str
    edge: str
    track: str
    accent: str
    on: str
    soft: str


THEMES = {
    "paper": Palette("Бело-чёрная", "F7F7F5", "FFFFFF", "23241F", "65675F", "DBDCD5",
                     "DDDED7", "30332C", "FFFFFF", "E9EBE4"),
    "ink": Palette("Чёрно-белая", "1D1E20", "27282A", "F4F4F0", "B4B5AF", "424346",
                   "515254", "F1F1E9", "20211F", "383A39"),
    "petal": Palette("Бело-розовая", "FFFCFD", "FFFFFF", "35232B", "80616F", "EBD9E0",
                     "EFDFE6", "AB3D6F", "FFFFFF", "F9E5EE"),
    "rose": Palette("Розово-белая", "F7CDDB", "FFF5F8", "412433", "775062", "DAA5B9",
                    "E7C4D1", "FFFAFC", "63273F", "F1BBCF"),
}
MODES = {"left": "Левая", "right": "Правая", "both": "Обе"}
TRACK_LEFT, TRACK_RIGHT = 40, 370
TRACK_Y = {"rate": 218, "delay_ms": 293}
FIELD_Y = {"rate": 172, "delay_ms": 247}
REGIONS = {
    **{mode: (22+i*124, 107, 118, 40) for i, mode in enumerate(MODES)},
    "turbo": (114, 173, 64, 25),
    "rate_field": (245, 172, 129, 30),
    "rate_slider": (29, 205, 352, 27),
    "delay_ms_field": (245, 247, 129, 30),
    "delay_ms_slider": (29, 280, 352, 27),
    "binding": (172, 329, 216, 39),
    **{theme: (250+i*35, 385, 32, 34) for i, theme in enumerate(THEMES)},
    "start": (22, 435, 366, 45),
}


def number(value):
    return format(value, ".8g").replace(".", ",")


def draw(app, art):
    s = app.settings
    p = THEMES[s.theme]
    accent_ink = p.on if s.theme == "rose" else p.accent
    clear(art.g, color(p.bg))

    def button_fill(control, base):
        weight = 0.13 if app.pressed == control else 0.06 if app.hover == control else 0
        return blend(base, p.text, weight) if weight else base

    def edge(key):
        return accent_ink if app.keyboard_focus and app.focus == key else p.edge

    art.box(22, 21, 43, 43, 12, p.accent)
    art.icon("pulse", 29, 28, 29, p.on)
    art.text("Пульс", 74, 15, 154, 34, 24, p.text, True)
    art.text("Автокликер", 76, 46, 156, 17, 12, p.muted)
    active = app.active
    art.box(284, 28, 104, 29, 14, p.soft)
    art.disk(298, 42.5, 3.2, accent_ink if active else p.muted)
    art.text("Работает" if active else "Готов", 306, 28, 73, 28, 12.5, p.text, active, 1)

    art.text("Кнопка мыши", 21, 77, 220, 23, 14, p.text, True)
    for key, label in MODES.items():
        x, y, w, h = REGIONS[key]
        selected = s.mode == key
        art.box(x, y, w, h, 9, button_fill(key, p.accent if selected else p.card),
                edge(key) if not selected or app.focus == key and app.keyboard_focus else None)
        ink = p.on if selected else p.text
        art.icon(key, x + (28 if key == "both" else 19), y+10, 20, ink)
        art.text(label, x + (52 if key == "both" else 43), y, 72, h, 14, ink, selected)

    art.box(22, 160, 366, 155, 13, p.card, p.edge)
    art.box(36, 237, 338, 1, 0.5, p.edge)
    for name, title, unit in [("rate", "Скорость", "кл/с"), ("delay_ms", "Задержка", "мс")]:
        y = FIELD_Y[name]
        art.text(title, 35, y, 90, 30, 14, p.text, True)
        if name == "rate":
            is_turbo = s.rate == 1000
            art.box(114, y+3, 64, 24, 11, button_fill("turbo", p.soft),
                    edge("turbo") if is_turbo or app.keyboard_focus and app.focus == "turbo" else None)
            art.icon("bolt", 121, y+9, 12, accent_ink)
            art.text("Турбо", 135, y+3, 39, 24, 11.5, accent_ink, is_turbo)
        value = getattr(s, name)
        control = name + "_field"
        art.box(245, y, 129, 30, 7, button_fill(control, p.bg),
                accent_ink if app.editing == name else edge(control))
        if app.editing != name:
            art.text(number(value), 249, y, 83, 30, 13, p.text, True, 2)
        art.text(unit, 336, y, 35, 30, 11, p.muted)
        low, high = app.slider_bounds(name)
        log = math.log if name == "rate" else math.log1p
        t = (log(value) - log(low)) / (log(high) - log(low))
        x = TRACK_LEFT + (TRACK_RIGHT - TRACK_LEFT) * min(1, max(0, t))
        cy = TRACK_Y[name]
        art.box(TRACK_LEFT, cy-2, TRACK_RIGHT-TRACK_LEFT, 4, 2, p.track)
        if x-TRACK_LEFT > 1:
            art.box(TRACK_LEFT, cy-2, x-TRACK_LEFT, 4, 2, accent_ink)
        if app.hover == name+"_slider" or app.keyboard_focus and app.focus == name+"_slider":
            art.disk(x, cy, 10.1, p.soft)
        art.disk(x, cy, 7.3, accent_ink)
        art.disk(x, cy, 3, p.card)

    art.text("Горячая клавиша", 21, 328, 150, 40, 14, p.text, True)
    art.box(172, 329, 216, 39, 9, button_fill("binding", p.card), edge("binding"))
    if app.chord.recording:
        label = chord_text(app.chord.seen) if app.chord.seen else "Нажмите клавиши…"
    else:
        label = chord_text(s.binding)
    art.text(label, 178, 329, 174, 39, 13, accent_ink, True, 1)
    art.icon("edit", 359, 340, 16, p.muted)
    art.text("Тема", 21, 380, 198, 22, 14, p.text, True)
    art.text(p.name, 22, 401, 200, 18, 12, p.muted)
    for theme, pal in THEMES.items():
        x = REGIONS[theme][0] + 16
        if theme == s.theme or app.keyboard_focus and app.focus == theme:
            art.disk(x, 402, 14, accent_ink)
            art.disk(x, 402, 12.5, p.bg)
        art.disk(x, 402, 10.7, p.muted if app.hover == theme else p.edge)
        art.disk(x, 402, 9.5, pal.bg)
        art.disk(x, 402, 4.7, pal.accent)

    art.box(22, 435, 366, 45, 10, button_fill("start", p.accent),
            edge("start") if app.focus == "start" and app.keyboard_focus else None)
    art.icon("stop" if active else "play", 144 if active else 158, 449, 17, p.on)
    art.text("Остановить" if active else "Начать", 168 if active else 182, 435, 110, 45, 15, p.on, True)
    if app.notice:
        art.text(app.notice, 12, 481, 386, 18, 11, p.text, False, 1)
