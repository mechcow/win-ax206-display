"""Render widgets: text, bar, arc gauge, sparkline, image.

Each widget is constructed once from its validated theme config (fonts
and images loaded up front, never per frame) and re-rendered every tick
with the current sensor values dict.
"""

from __future__ import annotations

import logging
import os
import random
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageOps

from .theme import Theme, load_font

log = logging.getLogger(__name__)

MISSING_TEXT = "--"

# Slideshow: image extensions Pillow can open, and how often a running
# slideshow rescans its folder so newly synced photos appear without a restart.
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
RESCAN_INTERVAL = 30.0


def _to_rgb(value, default):
    """Parse a widget colour that the theme loader left as a raw string
    (only 'color'/'bg_color'/'time_color' are pre-converted). Falls back to
    `default` on anything unparseable."""
    if value is None:
        return default
    if isinstance(value, (tuple, list)):
        return tuple(value)[:3]
    try:
        return ImageColor.getrgb(value)[:3]
    except (ValueError, TypeError):
        return default


def _draw_text(draw, pos, text, font, fill, anchor="la", shadow=False):
    """draw.text() with an optional 1-px-ish black drop shadow, for
    legibility over photos."""
    if shadow:
        draw.text((pos[0] + 2, pos[1] + 2), text, font=font,
                  fill=(0, 0, 0), anchor=anchor)
    draw.text(pos, text, font=font, fill=fill, anchor=anchor)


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
        self.shadow = bool(cfg.get("shadow", False))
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
        _draw_text(draw, self.pos, text, self.font, self.color,
                   self.anchor, self.shadow)


class BarWidget(Widget):
    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        self.size = cfg["size"]
        self.min = float(cfg.get("min", 0))
        self.max = float(cfg.get("max", 100))
        self.bg_color = cfg.get("bg_color", (40, 44, 52))
        # Defaults to the fill colour, so themes that don't set it look
        # exactly as before.
        self.outline_color = _to_rgb(cfg.get("outline_color"), self.color)

    def render(self, draw, values, now, canvas):
        x, y = self.pos
        w, h = self.size
        draw.rectangle((x, y, x + w - 1, y + h - 1), fill=self.bg_color,
                       outline=self.outline_color, width=1)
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


class SlideshowWidget(Widget):
    """Photo-frame slideshow: cycle the images in a folder, one every
    `interval` seconds. Decode/resize happens only when the photo changes
    (cached between frames), so an unchanged photo costs nothing and - with
    a static clock above it - the app's frame diff skips the blit entirely.

    Config: folder (required), interval (s, default 10), size (default the
    canvas size), fit (cover|contain, default cover), order
    (sequential|random, default sequential), recursive (default false),
    background (letterbox colour for 'contain', default the theme background).
    A missing/empty folder or an unreadable file never crashes - it just
    draws a hint or skips the file."""

    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        folder = Path(os.path.expanduser(str(cfg["folder"])))
        self.folder = folder if folder.is_absolute() else theme.base_dir / folder
        self.interval = float(cfg.get("interval", 10))
        self.size = tuple(cfg["size"]) if "size" in cfg else None
        self.fit = cfg.get("fit", "cover")
        self.order = cfg.get("order", "sequential")
        self.recursive = bool(cfg.get("recursive", False))
        self.background = _to_rgb(cfg.get("background"), theme.background)
        self.hint_font = load_font(theme.defaults["font"], 20)
        self._files: list[Path] = []
        self._index = 0
        self._cached: Image.Image | None = None
        self._last_switch: datetime | None = None
        self._scanned_mono = 0.0
        self._scan()

    def _scan(self):
        try:
            walk = self.folder.rglob("*") if self.recursive \
                else self.folder.iterdir()
            files = sorted(p for p in walk
                           if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
        except OSError:
            files = []
        # Keep showing the current photo across a rescan if it's still there.
        current = (self._files[self._index]
                   if self._files and self._index < len(self._files) else None)
        self._files = files
        if current is not None and current in files:
            self._index = files.index(current)
        elif self._index >= len(files):
            self._index = 0
        self._scanned_mono = time.monotonic()

    def _pick_next(self):
        n = len(self._files)
        if self.order == "random" and n > 1:
            nxt = random.randrange(n - 1)      # never repeat the current photo
            return nxt + 1 if nxt >= self._index else nxt
        return (self._index + 1) % n

    def _advance(self, now, first=False):
        if not first:
            self._index = self._pick_next()
        self._cached = self._load_current()
        self._last_switch = now

    def _load_current(self):
        n = len(self._files)
        for offset in range(n):                # skip unreadable files
            idx = (self._index + offset) % n
            path = self._files[idx]
            try:
                with Image.open(path) as img:
                    fitted = self._fit(ImageOps.exif_transpose(img))
                self._index = idx
                return fitted
            except (OSError, ValueError) as exc:
                log.warning("slideshow: cannot load %s (%s) - skipping",
                            path, exc)
        return None

    def _fit(self, img):
        img = img.convert("RGB")
        if self.fit == "contain":
            out = Image.new("RGB", self.size, self.background)
            thumb = img.copy()
            thumb.thumbnail(self.size, Image.LANCZOS)
            out.paste(thumb, ((self.size[0] - thumb.width) // 2,
                              (self.size[1] - thumb.height) // 2))
            return out
        return ImageOps.fit(img, self.size, Image.LANCZOS)

    def _draw_hint(self, draw):
        draw.text((self.pos[0] + self.size[0] // 2,
                   self.pos[1] + self.size[1] // 2),
                  f"Add photos to {self.folder}", font=self.hint_font,
                  fill=self.color, anchor="mm")

    def render(self, draw, values, now, canvas):
        if self.size is None:
            self.size = canvas.size
        if time.monotonic() - self._scanned_mono >= RESCAN_INTERVAL:
            self._scan()
        if not self._files:
            self._cached = None
            self._draw_hint(draw)
            return
        if self._last_switch is None:
            self._advance(now, first=True)
        elif (now - self._last_switch).total_seconds() >= self.interval:
            self._advance(now)
        if self._cached is not None:
            canvas.paste(self._cached, tuple(self.pos))
        else:
            self._draw_hint(draw)


class AgendaWidget(Widget):
    """Upcoming calendar events, read from the flat calendar.* keys a
    calendar source emits (calendar.count + calendar.event{i}.time/title).
    Pure presentation - no plumbing beyond the values dict - so it shows
    'No upcoming events' whenever those keys are absent.

    Config: pos, size [w, h] (both required), max_events (default 4),
    font/font_size/color, time_color, line_height, title (optional header),
    empty_text, shadow."""

    def __init__(self, cfg, theme):
        super().__init__(cfg, theme)
        self.size = tuple(cfg["size"])
        self.max_events = int(cfg.get("max_events", 4))
        font_size = int(cfg.get("font_size", theme.defaults["font_size"]))
        self.font = load_font(cfg.get("font", theme.defaults["font"]), font_size)
        self.line_height = int(cfg.get("line_height", font_size + 8))
        self.time_color = _to_rgb(cfg.get("time_color"), self.color)
        self.title = cfg.get("title")
        self.empty_text = cfg.get("empty_text", "No upcoming events")
        self.shadow = bool(cfg.get("shadow", False))

    def _truncate(self, draw, text, max_w):
        if max_w <= 0:
            return ""
        if draw.textlength(text, font=self.font) <= max_w:
            return text
        while text and draw.textlength(text + "…", font=self.font) > max_w:
            text = text[:-1]
        return text + "…" if text else ""

    def render(self, draw, values, now, canvas):
        x, y = self.pos
        w, h = self.size
        cursor = y
        if self.title:
            _draw_text(draw, (x, cursor), self.title, self.font, self.color,
                       shadow=self.shadow)
            cursor += self.line_height
        count = int(values.get("calendar.count", 0) or 0)
        shown = min(self.max_events, count)
        if shown == 0:
            _draw_text(draw, (x, cursor), self.empty_text, self.font,
                       self.color, shadow=self.shadow)
            return
        for i in range(shown):
            if cursor + self.line_height > y + h:
                break
            time_str = str(values.get(f"calendar.event{i}.time", ""))
            title = str(values.get(f"calendar.event{i}.title", ""))
            tx = x
            if time_str:
                _draw_text(draw, (tx, cursor), time_str, self.font,
                           self.time_color, shadow=self.shadow)
                tx += int(draw.textlength(time_str, font=self.font)) + 10
            title = self._truncate(draw, title, x + w - tx)
            _draw_text(draw, (tx, cursor), title, self.font, self.color,
                       shadow=self.shadow)
            cursor += self.line_height


WIDGET_CLASSES = {
    "text": TextWidget,
    "bar": BarWidget,
    "gauge": GaugeWidget,
    "sparkline": SparklineWidget,
    "image": ImageWidget,
    "slideshow": SlideshowWidget,
    "agenda": AgendaWidget,
}


def make_widget(cfg: dict, theme: Theme) -> Widget:
    return WIDGET_CLASSES[cfg["type"]](cfg, theme)
