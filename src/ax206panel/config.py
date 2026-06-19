"""Persisted user selections (currently just the chosen theme).

Stored as JSON under %APPDATA%\\ax206-panel\\config.json so a theme
picked from the tray survives restarts - including the elevated logon
task, which (when installed without an explicit --theme) reads it back.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

APP_DIR = "ax206-panel"


def config_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_DIR / "config.json"


def _load() -> dict:
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def saved_theme() -> str | None:
    """The theme path last selected from the tray, or None if unset."""
    theme = _load().get("theme")
    return theme if isinstance(theme, str) else None


def save_theme(path: str) -> None:
    """Persist the selected theme path. Best effort: a read-only config
    dir just means the choice won't survive a restart (logged, not fatal)."""
    data = _load()
    data["theme"] = str(path)
    target = config_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError as exc:
        log.warning("could not save theme selection to %s: %s", target, exc)
