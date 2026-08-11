"""Generate themes/images/nvidia_bg.png, the static chrome for nvidia.yaml.

The AIDA64 "Nvidia" panel is a grid of black cells separated by gray rules,
with green pixel-art icons and tick rulers above the load bars. None of that
changes between frames, so it is baked into one background image that the
theme draws first; only sensor-bound values stay as widgets.

Run after editing the geometry below:

    python tools/gen_nvidia_theme_assets.py

The geometry was measured from the original 807x470 screenshot, which maps
essentially 1:1 onto the AX206's 800x480 panel.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ax206panel.render.theme import load_font  # noqa: E402

WIDTH, HEIGHT = 800, 480

BLACK = (0, 0, 0)
FRAME = (41, 44, 41)        # the grid rules between cells
ICON_BG = (24, 24, 24)      # icon cell fill
GREEN = (0, 255, 0)         # accents, bar fills, tag text
MID_GREEN = (33, 182, 24)   # icon bodies
DIM_GREEN = (16, 74, 16)    # icon interiors
SCREEN = (16, 20, 16)       # monitor glass: near black with a green cast
GRAY = (150, 150, 150)      # GPU bracket, NIC leads, bezels
DIM_GRAY = (90, 90, 90)     # ruler ticks

RULE = 3                    # grid rule thickness

# -- grid ----------------------------------------------------------------
# Horizontal rules span a panel's full width; vertical ones only the bands
# noted, exactly as in the reference.
PANEL_L, PANEL_R = 10, 790          # outer left/right edges
MID_R, MID_L = 395, 406             # inner edges of the left/right columns

TOP_Y = (11, 77, 181, 226, 331)     # rules of the CPU/GPU panels
BOT_Y = (345, 415, 467)             # rules of the network/display panels

# Bands between the rules (top of band, bottom of band).
BAND_HEADER = (14, 76)
BAND_GRAPH = (80, 180)
BAND_CLOCK = (184, 225)
BAND_BAR = (229, 330)
BAND_ICON2 = (348, 414)
BAND_TEXT2 = (418, 466)

ICON_SPLIT = 82                     # vertical rule after the CPU/NIC icon
SIDE_SPLIT = 293                    # vertical rule before the temperature column
MEM_SPLIT = 348                     # vertical rule before the RAM icon
PANEL_OFFSET = 396                  # left panel x + this = right panel x

# Load bars: the theme draws the fill, this draws the ruler above them.
BAR_X0, BAR_X1 = 20, 221
RULER_TICK_Y = 258                  # graduations hang above this baseline
RULER_LABEL_Y = 231                 # numerals sit clear above the ticks


def _rect(draw, x0, y0, x1, y1, fill):
    """Inclusive-coordinate filled rectangle (PIL's rectangle is inclusive
    on both ends, which is what all the measured coordinates assume)."""
    draw.rectangle((x0, y0, x1, y1), fill=fill)


# -- icons ---------------------------------------------------------------
# Each takes the icon cell's box and draws inside it. They are deliberately
# chunky: at 800x480 on a 3.5" panel, fine detail turns to mud.

def draw_cpu_icon(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    size = min(x1 - x0, y1 - y0) - 18
    left, top = cx - size // 2, cy - size // 2
    right, bottom = left + size, top + size

    # pin stubs on all four sides
    for i in range(3):
        offset = -size // 4 + i * (size // 4)
        draw.line((cx + offset, top - 7, cx + offset, top - 2), fill=MID_GREEN, width=3)
        draw.line((cx + offset, bottom + 2, cx + offset, bottom + 7), fill=MID_GREEN, width=3)
        draw.line((left - 7, cy + offset, left - 2, cy + offset), fill=MID_GREEN, width=3)
        draw.line((right + 2, cy + offset, right + 7, cy + offset), fill=MID_GREEN, width=3)

    draw.rounded_rectangle((left, top, right, bottom), radius=5,
                           fill=MID_GREEN, outline=GREEN, width=2)
    draw.rounded_rectangle((left + 5, top + 5, right - 5, bottom - 5), radius=3,
                           fill=DIM_GREEN, outline=MID_GREEN, width=1)
    font = load_font("Bahnschrift Condensed", 13)
    draw.text((cx, cy), "CPU", font=font, fill=GREEN, anchor="mm")


def draw_gpu_icon(draw, box):
    x0, y0, x1, y1 = box
    left, top = x0 + 6, y0 + 12
    right, bottom = x1 - 6, y1 - 16

    # PCB with the I/O bracket down its left edge and the PCIe fingers below
    _rect(draw, left + 8, top, right, bottom, GRAY)
    _rect(draw, left, top - 4, left + 7, bottom + 6, GRAY)
    for i in range(2):
        _rect(draw, left + 1, top + 4 + i * 12, left + 6, top + 11 + i * 12, ICON_BG)
    _rect(draw, left + 20, bottom + 1, left + 38, bottom + 5, GRAY)

    radius = (bottom - top) // 2 - 6
    fcx, fcy = left + 10 + radius, (top + bottom) // 2
    draw.ellipse((fcx - radius, fcy - radius, fcx + radius, fcy + radius),
                 fill=DIM_GREEN, outline=GREEN, width=2)
    for angle in range(0, 360, 60):  # blades
        draw.pieslice((fcx - radius + 2, fcy - radius + 2,
                       fcx + radius - 2, fcy + radius - 2),
                      angle, angle + 34, fill=GREEN)
    draw.ellipse((fcx - 3, fcy - 3, fcx + 3, fcy + 3), fill=DIM_GREEN)


def draw_ram_icon(draw, box):
    """DIMM standing on end, matching the reference's vertical RAM cell."""
    x0, y0, x1, y1 = box
    left, right = x0 + 8, x1 - 8
    top, bottom = y0 + 12, y1 - 12
    draw.rectangle((left, top, right, bottom), fill=SCREEN,
                   outline=MID_GREEN, width=2)
    chip_h = (bottom - top - 16) // 4
    for i in range(4):
        cy = top + 10 + i * chip_h
        _rect(draw, left + 5, cy, right - 5, cy + chip_h - 6, GREEN)
    # contact fingers along the outer edge
    for i in range(7):
        y = top + 6 + i * ((bottom - top - 12) // 6)
        draw.line((right + 1, y, right + 4, y), fill=GRAY, width=2)


def draw_vram_icon(draw, box):
    """Two memory packages, as the reference shows for GPU memory."""
    x0, y0, x1, y1 = box
    left, right = x0 + 6, x1 - 6
    height = (y1 - y0 - 34) // 2
    for i in range(2):
        top = y0 + 16 + i * (height + 12)
        bottom = top + height
        draw.rectangle((left, top, right, bottom), fill=SCREEN,
                       outline=MID_GREEN, width=2)
        for offset in (-8, 0, 8):  # die markings
            draw.line((left + 5, bottom - 5 + offset, right - 5, top + 5 + offset),
                      fill=MID_GREEN, width=1)
        for j in range(6):  # pins along the top and bottom edges
            x = left + 4 + j * ((right - left - 8) // 5)
            draw.line((x, top - 4, x, top - 1), fill=GRAY, width=2)
            draw.line((x, bottom + 1, x, bottom + 4), fill=GRAY, width=2)


def _screen(draw, left, top, right, bottom):
    """Monitor: gray bezel around near-black glass with a diagonal glint."""
    draw.rectangle((left, top, right, bottom), fill=GRAY)
    draw.rectangle((left + 3, top + 3, right - 3, bottom - 3), fill=SCREEN)
    draw.line((left + 6, bottom - 6, right - 7, top + 6), fill=MID_GREEN, width=1)


def draw_nic_icon(draw, box):
    """A host with three network leads - the reference's network glyph."""
    x0, y0, x1, y1 = box
    cx = (x0 + x1) // 2
    left, right = x0 + 8, x1 - 8
    top, bottom = y0 + 8, y0 + 38
    _screen(draw, left, top, right, bottom)
    draw.line((cx, bottom + 1, cx, bottom + 8), fill=GRAY, width=3)

    bus_y = bottom + 9
    draw.line((left + 2, bus_y, right - 2, bus_y), fill=GRAY, width=2)
    for x in (left + 2, cx, right - 2):
        draw.line((x, bus_y, x, bus_y + 5), fill=GRAY, width=2)
        _rect(draw, x - 6, bus_y + 5, x + 6, bus_y + 11, GRAY)


def draw_monitor_icon(draw, box):
    x0, y0, x1, y1 = box
    cx = (x0 + x1) // 2
    left, right = x0 + 6, x1 - 6
    top, bottom = y0 + 8, y1 - 20
    _screen(draw, left, top, right, bottom)
    draw.line((cx, bottom + 1, cx, bottom + 8), fill=GRAY, width=4)
    _rect(draw, cx - 12, bottom + 8, cx + 12, bottom + 12, GRAY)
    # cursor, as in the reference
    draw.polygon([(cx + 6, top + 12), (cx + 6, top + 26), (cx + 10, top + 22),
                  (cx + 15, top + 23)], fill=GREEN)


# -- ruler ---------------------------------------------------------------

def draw_ruler(draw, x0, x1):
    """0/50/100 scale above a load bar: a numeral row, then graduations."""
    font = load_font("Bahnschrift Condensed", 12)
    span = x1 - x0
    for percent in (0, 50, 100):
        x = x0 + round(span * percent / 100)
        anchor = "la" if percent == 0 else ("ra" if percent == 100 else "ma")
        draw.text((x, RULER_LABEL_Y), str(percent), font=font,
                  fill=DIM_GRAY, anchor=anchor)
    for percent in range(0, 101, 10):
        x = x0 + round(span * percent / 100)
        length = 12 if percent % 50 == 0 else 7
        draw.line((x, RULER_TICK_Y, x, RULER_TICK_Y - length),
                  fill=DIM_GRAY, width=1)


# -- assembly ------------------------------------------------------------

def _panel_rules(draw, left, right, horizontals):
    for y in horizontals:
        _rect(draw, left, y, right, y + RULE - 1, FRAME)
    top, bottom = horizontals[0], horizontals[-1] + RULE - 1
    _rect(draw, left, top, left + RULE - 1, bottom, FRAME)
    _rect(draw, right - RULE + 1, top, right, bottom, FRAME)


def _vrule(draw, x, y0, y1):
    _rect(draw, x, y0, x + RULE - 1, y1, FRAME)


def build_background() -> Image.Image:
    """The complete static chrome. Pure - no file I/O - so tests can call it."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BLACK)
    draw = ImageDraw.Draw(img)

    for dx in (0, PANEL_OFFSET):
        left = PANEL_L + dx
        right = MID_R + dx
        _panel_rules(draw, left, right, TOP_Y)
        _vrule(draw, ICON_SPLIT + dx, *BAND_HEADER)
        _vrule(draw, SIDE_SPLIT + dx, BAND_HEADER[0], BAND_GRAPH[1])
        _vrule(draw, MEM_SPLIT + dx, *BAND_BAR)

        # The two green caption strips in the temperature column sit on the
        # rule colour, which is what makes them read as labels.
        tag_left, tag_right = SIDE_SPLIT + dx + RULE, right - RULE
        _rect(draw, tag_left, BAND_GRAPH[0], tag_right, 97, FRAME)
        _rect(draw, tag_left, 163, tag_right, BAND_GRAPH[1], FRAME)

        _panel_rules(draw, left, right, BOT_Y)
        _vrule(draw, ICON_SPLIT + dx, *BAND_ICON2)

        draw_ruler(draw, BAR_X0 + dx, BAR_X1 + dx)

    icon_cells = {
        "cpu": (13, 14, 81, 76),
        "gpu": (409, 14, 477, 76),
        "ram": (351, 229, 392, 330),
        "vram": (747, 229, 788, 330),
        "nic": (13, 348, 81, 414),
        "mon": (409, 348, 477, 414),
    }
    painters = {"cpu": draw_cpu_icon, "gpu": draw_gpu_icon,
                "ram": draw_ram_icon, "vram": draw_vram_icon,
                "nic": draw_nic_icon, "mon": draw_monitor_icon}
    for key, box in icon_cells.items():
        _rect(draw, *box, ICON_BG)
        painters[key](draw, box)

    # Network throughput arrows (up = sent, down = received).
    _arrow(draw, 105, 352, 410, up=True)
    _arrow(draw, 377, 352, 410, up=False)

    return img


def _arrow(draw, cx, top, bottom, up: bool):
    shaft, head, head_len = 6, 12, 26
    if up:
        draw.polygon([(cx, top), (cx - head, top + head_len),
                      (cx + head, top + head_len)], fill=GREEN)
        _rect(draw, cx - shaft, top + head_len, cx + shaft, bottom, GREEN)
    else:
        draw.polygon([(cx, bottom), (cx - head, bottom - head_len),
                      (cx + head, bottom - head_len)], fill=GREEN)
        _rect(draw, cx - shaft, top, cx + shaft, bottom - head_len, GREEN)


def main() -> int:
    out = (Path(__file__).resolve().parents[1] / "themes" / "images"
           / "nvidia_bg.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    img = build_background()
    img.save(out)
    print(f"wrote {out} ({img.width}x{img.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
