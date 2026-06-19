"""Render widgets: text, bar, arc gauge, sparkline, image.

Each widget is constructed once from its validated theme config (fonts
and images loaded up front, never per frame) and re-rendered every tick
with the current sensor values dict.
"""

from __future__ import annotations

import logging
from collections import deque
from datetime import datetime

from PIL import Image, ImageDraw

from .theme import Theme, load_font

log = logging.getLogger(__name__)

MISSING_TEXT = "--"


class Widget:
    def __init__(self, cfg: dict, theme: Theme):
        self.cfg = cfg
        self.pos = cfg["pos"]
        self.sensor = cfg.get("sensor")
        self.color = cfg.get("color", theme.defaults["color"])

    def value(self, values: dict[str, float | str]) -> float | str | None:
        if self.sensor is None:
            return None
        return values.get(self.sensor)

    def number(self, values: dict[str, float | str]) -> float | None:
        """Like value(), but string sensors count as missing (bars,
        gauges and sparklines can't plot 'no network')."""
        value = self.value(values)
        return value if isinstance(value, (int, float)) else None

    def render(self, draw: ImageDraw.ImageDraw,
               values: dict[str, float | str], now: datetime,
               canvas: Image.Image) -> None:
        raise NotImplementedError


class TextWidget(Widget):
    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        self.static = cfg.get("text")          # strftime-expanded
        self.format = cfg.get("format", "{:.0f}")
        self.anchor = cfg.get("anchor", "la")  # PIL anchor, e.g. mm, ma, ra
        self.font = load_font(cfg.get("font", theme.defaults["font"]),
                              int(cfg.get("font_size",
                                          theme.defaults["font_size"])))

    def render(self, draw, values, now, canvas):
        if self.static is not None:
            # strftime only when there is a % code: Windows' strftime
            # rejects non-locale characters (e.g. arrows) in plain labels
            text = now.strftime(self.static) if "%" in self.static \
                else self.static
        else:
            value = self.value(values)
            if value is None:
                text = MISSING_TEXT
            elif isinstance(value, str):
                # string sensors (e.g. net.ip): numeric formats don't apply
                text = value
            else:
                text = self.format.format(value)
        draw.text(self.pos, text, font=self.font, fill=self.color,
                  anchor=self.anchor)


class BarWidget(Widget):
    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        self.size = cfg["size"]
        self.min = float(cfg.get("min", 0))
        self.max = float(cfg.get("max", 100))
        self.bg_color = cfg.get("bg_color", (40, 44, 52))

    def render(self, draw, values, now, canvas):
        x, y = self.pos
        w, h = self.size
        draw.rectangle((x, y, x + w - 1, y + h - 1), fill=self.bg_color,
                       outline=self.color, width=1)
        value = self.number(values)
        if value is None:
            return
        frac = max(0.0, min(1.0, (value - self.min) / (self.max - self.min)))
        fill_w = round((w - 4) * frac)
        if fill_w > 0:
            draw.rectangle((x + 2, y + 2, x + 2 + fill_w - 1, y + h - 3),
                           fill=self.color)


class GaugeWidget(Widget):
    """270-degree arc gauge. PIL angles: 0 = 3 o'clock, clockwise; the
    default 135..405 sweep puts the gap at the bottom."""

    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        size = cfg["size"]
        self.diameter = int(size if isinstance(size, (int, float)) else size[0])
        self.min = float(cfg.get("min", 0))
        self.max = float(cfg.get("max", 100))
        self.start = float(cfg.get("start_angle", 135))
        self.end = float(cfg.get("end_angle", 405))
        self.width = int(cfg.get("width", max(6, self.diameter // 12)))
        self.bg_color = cfg.get("bg_color", (40, 44, 52))
        self.show_value = cfg.get("show_value", True)
        self.format = cfg.get("format", "{:.0f}")
        self.font = load_font(cfg.get("font", theme.defaults["font"]),
                              int(cfg.get("font_size", self.diameter // 4)))

    def render(self, draw, values, now, canvas):
        x, y = self.pos
        bbox = (x, y, x + self.diameter - 1, y + self.diameter - 1)
        draw.arc(bbox, self.start, self.end, fill=self.bg_color,
                 width=self.width)
        value = self.number(values)
        if value is None:
            text = MISSING_TEXT
        else:
            frac = max(0.0, min(1.0,
                                (value - self.min) / (self.max - self.min)))
            if frac > 0:
                draw.arc(bbox, self.start,
                         self.start + (self.end - self.start) * frac,
                         fill=self.color, width=self.width)
            text = self.format.format(value)
        if self.show_value:
            center = (x + self.diameter // 2, y + self.diameter // 2)
            draw.text(center, text, font=self.font, fill=self.color,
                      anchor="mm")


class SparklineWidget(Widget):
    """Line graph of the sensor's recent history, one sample per pixel of
    width (so a 300px sparkline at 1 Hz shows 5 minutes)."""

    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        self.size = cfg["size"]
        self.min = float(cfg.get("min", 0))
        self.max = cfg.get("max", "auto")  # number or "auto"
        self.bg_color = cfg.get("bg_color")
        self.history: deque[float] = deque(maxlen=self.size[0])

    def render(self, draw, values, now, canvas):
        x, y = self.pos
        w, h = self.size
        if self.bg_color is not None:
            draw.rectangle((x, y, x + w - 1, y + h - 1), fill=self.bg_color)

        value = self.number(values)
        if value is not None:
            self.history.append(value)
        if not self.history:
            return

        if self.max == "auto":
            top = max(max(self.history), self.min + 1e-9)
        else:
            top = float(self.max)
        span = top - self.min

        points = []
        for i, sample in enumerate(self.history):
            frac = max(0.0, min(1.0, (sample - self.min) / span))
            points.append((x + i, y + h - 1 - round(frac * (h - 1))))
        if len(points) == 1:
            draw.point(points[0], fill=self.color)
        else:
            draw.line(points, fill=self.color, width=1)


class ImageWidget(Widget):
    """User-provided image (PNG/JPG/...), loaded once at theme load.
    Relative paths resolve against the theme file's directory. A missing
    or unreadable file logs a warning and renders nothing, so a theme
    shipped with placeholder paths still works."""

    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        path = theme.base_dir / cfg["path"]
        self.image = None
        try:
            img = Image.open(path)
            img.load()
        except (OSError, ValueError) as exc:
            log.warning("image widget: cannot load %s (%s) - skipping", path, exc)
            return
        if "size" in cfg:
            img = img.resize(cfg["size"], Image.LANCZOS)
        if int(cfg.get("opacity", 100)) < 100:
            img = img.convert("RGBA")
            alpha = img.getchannel("A").point(
                lambda a: a * int(cfg["opacity"]) // 100)
            img.putalpha(alpha)
        self.image = img.convert("RGBA") if img.mode != "RGB" else img

    def render(self, draw, values, now, canvas):
        if self.image is None:
            return
        mask = self.image if self.image.mode == "RGBA" else None
        canvas.paste(self.image, self.pos, mask)


WIDGET_CLASSES = {
    "text": TextWidget,
    "bar": BarWidget,
    "gauge": GaugeWidget,
    "sparkline": SparklineWidget,
    "image": ImageWidget,
}


def make_widget(cfg: dict, theme: Theme) -> Widget:
    return WIDGET_CLASSES[cfg["type"]](cfg, theme)
