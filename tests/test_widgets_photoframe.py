"""Slideshow + agenda widget tests (no device, no Google credentials)."""

from datetime import datetime, timedelta

import pytest
from PIL import Image, ImageDraw

from ax206panel.render.theme import ThemeError, load_theme
from ax206panel.render.widgets import make_widget

T0 = datetime(2026, 6, 21, 12, 0, 0)


def build(tmp_path, body):
    path = tmp_path / "theme.yaml"
    path.write_text(body, encoding="utf-8")
    theme = load_theme(path)
    return make_widget(theme.widgets[0], theme)


def make_photos(folder, n):
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        Image.new("RGB", (20, 20), (40 * i + 10, 0, 0)).save(folder / f"p{i}.png")


def canvas_draw(size=(40, 40)):
    img = Image.new("RGB", size, (0, 0, 0))
    return img, ImageDraw.Draw(img)


# ---- slideshow ------------------------------------------------------------

SLIDESHOW = """
size: [40, 40]
widgets:
  - type: slideshow
    pos: [0, 0]
    folder: pics
    interval: 10
"""


def test_slideshow_advances_after_interval(tmp_path):
    make_photos(tmp_path / "pics", 3)
    w = build(tmp_path, SLIDESHOW)
    img, draw = canvas_draw()

    w.render(draw, {}, T0, img)
    first = w._index
    assert img.getbbox() is not None          # a photo was drawn

    w.render(draw, {}, T0 + timedelta(seconds=5), img)
    assert w._index == first                   # too soon - no change

    w.render(draw, {}, T0 + timedelta(seconds=11), img)
    assert w._index != first                   # advanced to the next photo


def test_slideshow_fills_widget_size(tmp_path):
    make_photos(tmp_path / "pics", 1)
    w = build(tmp_path, SLIDESHOW)
    img, draw = canvas_draw()
    w.render(draw, {}, T0, img)
    assert w._cached.size == (40, 40)          # defaulted to the canvas size


def test_slideshow_contain_letterboxes(tmp_path):
    make_photos(tmp_path / "pics", 1)
    w = build(tmp_path, """
size: [40, 40]
widgets:
  - type: slideshow
    pos: [0, 0]
    folder: pics
    fit: contain
    background: "#0000ff"
""")
    img, draw = canvas_draw()
    w.render(draw, {}, T0, img)
    assert w._cached.size == (40, 40)


def test_slideshow_empty_folder_does_not_crash(tmp_path):
    (tmp_path / "pics").mkdir()
    w = build(tmp_path, SLIDESHOW)
    img, draw = canvas_draw()
    w.render(draw, {}, T0, img)                # draws a hint, no exception
    assert w._cached is None


def test_slideshow_missing_folder_does_not_crash(tmp_path):
    w = build(tmp_path, """
size: [40, 40]
widgets:
  - type: slideshow
    pos: [0, 0]
    folder: no_such_dir
""")
    img, draw = canvas_draw()
    w.render(draw, {}, T0, img)
    assert w._cached is None


def test_slideshow_skips_unreadable_file(tmp_path):
    pics = tmp_path / "pics"
    make_photos(pics, 1)
    (pics / "broken.png").write_text("not an image")
    w = build(tmp_path, SLIDESHOW)
    img, draw = canvas_draw()
    w.render(draw, {}, T0, img)
    assert w._cached is not None              # fell back to the valid photo


# ---- agenda ---------------------------------------------------------------

AGENDA = """
size: [200, 100]
widgets:
  - type: agenda
    pos: [0, 0]
    size: [200, 100]
    title: "Upcoming"
"""


def test_agenda_renders_events(tmp_path):
    w = build(tmp_path, AGENDA)
    img, draw = canvas_draw((200, 100))
    values = {
        "calendar.count": 2.0,
        "calendar.event0.time": "14:00", "calendar.event0.title": "Standup",
        "calendar.event1.time": "All day", "calendar.event1.title": "Holiday",
    }
    w.render(draw, values, T0, img)
    assert img.getbbox() is not None


def test_agenda_empty_shows_placeholder(tmp_path):
    w = build(tmp_path, AGENDA)
    img, draw = canvas_draw((200, 100))
    w.render(draw, {}, T0, img)               # no calendar keys at all
    assert img.getbbox() is not None          # the empty_text was drawn


# ---- validation -----------------------------------------------------------

def test_slideshow_requires_folder(tmp_path):
    with pytest.raises(ThemeError, match="missing 'folder'"):
        load_theme(_write(tmp_path, """
widgets:
  - type: slideshow
    pos: [0, 0]
"""))


def test_slideshow_rejects_bad_fit(tmp_path):
    with pytest.raises(ThemeError, match="fit"):
        load_theme(_write(tmp_path, """
widgets:
  - type: slideshow
    pos: [0, 0]
    folder: pics
    fit: stretch
"""))


def test_agenda_requires_size(tmp_path):
    with pytest.raises(ThemeError, match="missing 'size'"):
        load_theme(_write(tmp_path, """
widgets:
  - type: agenda
    pos: [0, 0]
"""))


def _write(tmp_path, body):
    path = tmp_path / "bad.yaml"
    path.write_text(body, encoding="utf-8")
    return path
