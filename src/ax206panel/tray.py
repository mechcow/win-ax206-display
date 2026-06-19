"""System tray icon (pystray): pause/resume, theme picker, reload, quit."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

import pystray
from pystray import Menu, MenuItem

from .app import App


def _icon_image() -> Image.Image:
    """Tiny gauge-arc logo, drawn so we ship no binary assets."""
    img = Image.new("RGBA", (64, 64), (13, 17, 23, 255))
    draw = ImageDraw.Draw(img)
    draw.arc((8, 8, 55, 55), 135, 405, fill=(48, 54, 61, 255), width=9)
    draw.arc((8, 8, 55, 55), 135, 330, fill=(63, 185, 80, 255), width=9)
    return img


def _list_themes(app: App) -> list[Path]:
    """The *.yaml files alongside the active theme - i.e. the themes/
    directory for the shipped themes, or wherever a custom theme lives."""
    theme_dir = Path(app.theme_path).resolve().parent
    return sorted(theme_dir.glob("*.yaml"))


def _theme_menu(app: App) -> Menu:
    """Radio submenu of available themes; the checkmark tracks the active
    one (re-evaluated each time the menu opens, so file/default changes
    show too)."""

    def make_pick(path_str: str):
        def on_pick(icon, item):
            app.set_theme(path_str)
        return on_pick

    def is_current(path_str: str) -> bool:
        return Path(app.theme_path).resolve() == Path(path_str).resolve()

    items = []
    for path in _list_themes(app):
        path_str = str(path)
        items.append(MenuItem(
            path.stem,
            make_pick(path_str),
            checked=lambda item, p=path_str: is_current(p),
            radio=True,
        ))
    return Menu(*items)


def run_tray(app: App) -> None:
    """Run the tray icon on the calling (main) thread; blocks until Quit."""

    def on_toggle(icon, item):
        app.toggle_pause()

    def on_reload(icon, item):
        app.request_theme_reload()

    def on_quit(icon, item):
        icon.stop()

    menu = Menu(
        MenuItem(lambda item: "Resume" if app.paused else "Pause", on_toggle),
        MenuItem("Theme", _theme_menu(app)),
        MenuItem("Reload theme", on_reload),
        Menu.SEPARATOR,
        MenuItem("Quit", on_quit),
    )
    icon = pystray.Icon("ax206-panel", _icon_image(), "AX206 Panel", menu)
    icon.run()
