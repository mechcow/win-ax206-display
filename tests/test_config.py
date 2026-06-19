"""Theme persistence (config store), App.set_theme, and the startup/
tray theme resolution. No device or display needed - App.__init__ opens
nothing and the tray helpers are pure path logic."""

from argparse import Namespace
from pathlib import Path

import pytest

from ax206panel import config
from ax206panel.app import App

REPO = Path(__file__).resolve().parents[1]
THEMES_DIR = REPO / "themes"
DEFAULT_THEME = THEMES_DIR / "default.yaml"
NETWORK_THEME = THEMES_DIR / "network.yaml"


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Point %APPDATA% at a temp dir so tests never touch the real config."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def test_saved_theme_absent_by_default():
    assert config.saved_theme() is None


def test_save_then_load_round_trips():
    config.save_theme("C:/themes/network.yaml")
    assert config.saved_theme() == "C:/themes/network.yaml"


def test_save_theme_overwrites():
    config.save_theme("a.yaml")
    config.save_theme("b.yaml")
    assert config.saved_theme() == "b.yaml"


def test_corrupt_config_is_ignored(isolated_config):
    config.config_path().parent.mkdir(parents=True, exist_ok=True)
    config.config_path().write_text("{not json", encoding="utf-8")
    assert config.saved_theme() is None  # no crash, treated as empty


def test_app_set_theme_persists_and_requests_reload():
    app = App(theme_path=str(DEFAULT_THEME))
    app.set_theme(str(NETWORK_THEME))
    assert app.theme_path == str(NETWORK_THEME)
    assert app._reload_requested.is_set()
    assert config.saved_theme() == str(NETWORK_THEME)


def test_app_set_theme_same_theme_is_noop():
    app = App(theme_path=str(DEFAULT_THEME))
    app.set_theme(str(DEFAULT_THEME))  # identical path
    assert not app._reload_requested.is_set()
    assert config.saved_theme() is None  # nothing persisted


def test_resolve_theme_prefers_explicit_flag():
    from ax206panel.__main__ import resolve_theme_path

    config.save_theme(str(NETWORK_THEME))
    assert resolve_theme_path(Namespace(theme="explicit.yaml")) == "explicit.yaml"


def test_resolve_theme_uses_saved_when_no_flag():
    from ax206panel.__main__ import resolve_theme_path

    config.save_theme(str(NETWORK_THEME))
    assert resolve_theme_path(Namespace(theme=None)) == str(NETWORK_THEME)


def test_resolve_theme_falls_back_to_default():
    from ax206panel.__main__ import default_theme_path, resolve_theme_path

    # saved path no longer exists -> ignore it, use default
    config.save_theme(str(THEMES_DIR / "deleted.yaml"))
    assert resolve_theme_path(Namespace(theme=None)) == default_theme_path()


def test_tray_lists_shipped_themes():
    from ax206panel import tray

    app = App(theme_path=str(DEFAULT_THEME))
    names = {p.stem for p in tray._list_themes(app)}
    assert {"default", "network", "graphs", "showcase"} <= names
