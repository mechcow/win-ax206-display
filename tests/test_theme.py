"""Theme loading/validation and render engine tests (no device, no fonts
guaranteed - widget output is checked structurally, not byte-golden)."""

from pathlib import Path

import pytest

from ax206panel.render.engine import RenderEngine
from ax206panel.render.theme import ThemeError, load_theme

REPO = Path(__file__).resolve().parents[1]
THEMES_DIR = REPO / "themes"
DEFAULT_THEME = THEMES_DIR / "default.yaml"

SAMPLE_VALUES = {
    "cpu.temp": 55.0, "cpu.load": 42.0, "cpu.power_w": 28.0,
    "cpu.freq_ghz": 4.2, "cpu.clock_mhz": 4200.0, "cpu.voltage": 1.248,
    "gpu.temp": 60.0, "gpu.load": 13.0, "gpu.temp_hotspot": 71.0,
    "gpu.clock_mhz": 1815.0, "gpu.mem_clock_mhz": 7001.0,
    "gpu.mem_used_mb": 1179.0, "gpu.voltage": 0.92, "gpu.power_w": 130.0,
    "fan.cpu": 1870.0, "fan.gpu": 1115.0, "board.v12": 11.981,
    "ram.percent": 51.0, "ram.used_gb": 16.2, "ram.used_mb": 16588.8,
    "ram.total_gb": 31.7, "ram.clock_mhz": 1800.0,
    "swap.percent": 5.0,
    "net.down_mbps": 12.5, "net.up_mbps": 1.2,
    "net.down_kbps": 1562.5, "net.up_kbps": 150.0,
    "net.recv_gb": 102.4, "net.sent_gb": 9.6, "net.ip": "192.168.1.50",
    "disk.used_percent": 44.0,
    "disk.read_mbps": 80.0, "disk.write_mbps": 25.0,
    "uptime.hours": 31.5, "proc.count": 312.0,
    "display.width": 3440.0, "display.height": 1440.0, "display.hz": 144.0,
    "display.mode": "3440 x 1440", "audio.volume": 80.0,
    "fps.value": 143.0, "fps.app": "doom.exe",
}


def write_theme(tmp_path, body: str) -> Path:
    path = tmp_path / "theme.yaml"
    path.write_text(body, encoding="utf-8")
    return path


def test_default_theme_loads():
    theme = load_theme(DEFAULT_THEME)
    assert theme.size == (800, 480)
    assert theme.widgets
    types = {w["type"] for w in theme.widgets}
    assert types == {"text", "bar", "gauge", "sparkline"}


def test_default_theme_renders():
    engine = RenderEngine(load_theme(DEFAULT_THEME))
    img = engine.render(SAMPLE_VALUES)
    assert img.size == (800, 480)
    # something other than the background got drawn
    colors = {color for _, color in img.getcolors(maxcolors=100000)}
    assert len(colors) > 10


def test_render_with_missing_values_does_not_crash():
    engine = RenderEngine(load_theme(DEFAULT_THEME))
    img = engine.render({})  # every sensor shows the "--" placeholder
    assert img.size == (800, 480)


@pytest.mark.parametrize("path", sorted(THEMES_DIR.glob("*.yaml")),
                         ids=lambda p: p.stem)
def test_shipped_themes_load_and_render(path):
    engine = RenderEngine(load_theme(path))
    assert engine.render(SAMPLE_VALUES).size == (800, 480)
    engine.render({})  # and with everything missing


def test_nvidia_background_asset_matches_the_theme():
    """The theme positions its widgets against the baked chrome, so the
    committed PNG must stay panel-sized. Regenerate it with
    tools/gen_nvidia_theme_assets.py after changing the geometry."""
    from PIL import Image

    with Image.open(THEMES_DIR / "images" / "nvidia_bg.png") as img:
        assert img.size == (800, 480)


def test_bar_outline_colour_defaults_to_the_fill(tmp_path):
    from ax206panel.render.widgets import BarWidget

    path = write_theme(tmp_path, """
size: [100, 40]
widgets:
  - type: bar
    pos: [0, 0]
    size: [50, 10]
    sensor: cpu.load
    color: "#00ff00"
  - type: bar
    pos: [0, 20]
    size: [50, 10]
    sensor: cpu.load
    color: "#00ff00"
    outline_color: "#c8c8c8"
""")
    engine = RenderEngine(load_theme(path))
    bars = [w for w in engine._widgets if isinstance(w, BarWidget)]
    assert bars[0].outline_color == bars[0].color == (0, 255, 0)
    assert bars[1].outline_color == (200, 200, 200)
    assert bars[1].color == (0, 255, 0)


def test_string_sensor_renders_as_text(tmp_path):
    path = write_theme(tmp_path, """
size: [200, 100]
widgets:
  - type: text
    pos: [0, 0]
    sensor: net.ip
  - type: bar              # numeric widget on a string sensor: stays empty
    pos: [0, 50]
    size: [100, 10]
    sensor: net.ip
""")
    engine = RenderEngine(load_theme(path))
    img = engine.render({"net.ip": "10.0.0.7"})
    assert img.size == (200, 100)


def test_image_widget_renders(tmp_path):
    from PIL import Image

    Image.new("RGBA", (40, 40), (255, 0, 0, 255)).save(tmp_path / "img.png")
    path = write_theme(tmp_path, """
size: [100, 100]
background: "#000000"
widgets:
  - type: image
    pos: [10, 10]
    path: img.png
    size: [20, 20]
""")
    theme = load_theme(path)
    assert theme.base_dir == tmp_path.resolve()
    img = RenderEngine(theme).render({})
    assert img.getpixel((15, 15)) == (255, 0, 0)
    assert img.getpixel((50, 50)) == (0, 0, 0)


def test_image_widget_missing_file_renders_nothing(tmp_path):
    path = write_theme(tmp_path, """
size: [100, 100]
background: "#000000"
widgets:
  - type: image
    pos: [0, 0]
    path: no_such_image.png
""")
    img = RenderEngine(load_theme(path)).render({})
    assert img.getcolors() == [(100 * 100, (0, 0, 0))]


def test_image_widget_requires_path(tmp_path):
    path = write_theme(tmp_path, """
widgets:
  - type: image
    pos: [0, 0]
""")
    with pytest.raises(ThemeError, match="missing 'path'"):
        load_theme(path)


def test_sparkline_history_accumulates():
    engine = RenderEngine(load_theme(DEFAULT_THEME))
    sparklines = [w for w in engine._widgets
                  if type(w).__name__ == "SparklineWidget"]
    assert sparklines
    for i in range(5):
        engine.render(dict(SAMPLE_VALUES, **{"net.down_mbps": float(i)}))
    assert len(sparklines[0].history) == 5


def test_missing_file():
    with pytest.raises(ThemeError, match="not found"):
        load_theme("no/such/theme.yaml")


def test_unknown_widget_type(tmp_path):
    path = write_theme(tmp_path, """
widgets:
  - type: blink
    pos: [0, 0]
""")
    with pytest.raises(ThemeError, match="unknown type 'blink'"):
        load_theme(path)


def test_missing_required_key(tmp_path):
    path = write_theme(tmp_path, """
widgets:
  - type: bar
    pos: [0, 0]
    size: [100, 10]
""")
    with pytest.raises(ThemeError, match="missing 'sensor'"):
        load_theme(path)


def test_bad_color(tmp_path):
    path = write_theme(tmp_path, """
background: "not-a-color"
widgets:
  - type: text
    pos: [0, 0]
    text: "hi"
""")
    with pytest.raises(ThemeError, match="invalid color"):
        load_theme(path)


def test_text_needs_text_or_sensor(tmp_path):
    path = write_theme(tmp_path, """
widgets:
  - type: text
    pos: [0, 0]
""")
    with pytest.raises(ThemeError, match="needs 'text' or 'sensor'"):
        load_theme(path)


MINIMAL_WIDGET = """
widgets:
  - type: text
    pos: [0, 0]
    text: "hi"
"""


def test_m6_flags_default_off():
    theme = load_theme(DEFAULT_THEME)
    assert theme.partial_blit is False
    assert theme.schedule is None


def test_brightness_schedule_parses(tmp_path):
    path = write_theme(tmp_path, """
brightness_schedule:
  day: 7
  night: 1
  day_start: "07:00"
  night_start: "22:30"
experimental_partial_blit: true
""" + MINIMAL_WIDGET)
    theme = load_theme(path)
    assert theme.partial_blit is True
    sched = theme.schedule
    assert (sched.day_level, sched.night_level) == (7, 1)
    assert (sched.day_start, sched.night_start) == (7 * 60, 22 * 60 + 30)


def test_schedule_brightness_at():
    from ax206panel.render.theme import Schedule

    sched = Schedule(day_level=7, night_level=1,
                     day_start=7 * 60, night_start=22 * 60)
    assert sched.brightness_at(6 * 60 + 59) == 1
    assert sched.brightness_at(7 * 60) == 7
    assert sched.brightness_at(12 * 60) == 7
    assert sched.brightness_at(22 * 60) == 1
    assert sched.brightness_at(23 * 60) == 1

    # day period crossing midnight (night-shift user)
    flipped = Schedule(day_level=7, night_level=1,
                       day_start=22 * 60, night_start=6 * 60)
    assert flipped.brightness_at(23 * 60) == 7
    assert flipped.brightness_at(2 * 60) == 7
    assert flipped.brightness_at(12 * 60) == 1


def test_schedule_bad_time(tmp_path):
    path = write_theme(tmp_path, """
brightness_schedule:
  day: 7
  night: 1
  day_start: "7am"
  night_start: "22:00"
""" + MINIMAL_WIDGET)
    with pytest.raises(ThemeError, match="expected time 'HH:MM'"):
        load_theme(path)


def test_schedule_bad_level(tmp_path):
    path = write_theme(tmp_path, """
brightness_schedule:
  day: 9
  night: 1
  day_start: "07:00"
  night_start: "22:00"
""" + MINIMAL_WIDGET)
    with pytest.raises(ThemeError, match="must be 0-7"):
        load_theme(path)
