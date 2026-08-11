"""Sensor sources: psutil (always available), LibreHardwareMonitor,
Windows desktop state (display/volume/RAM clock), RTSS frame rate, and
Google Calendar."""

from __future__ import annotations

import logging

from .base import SensorError, SensorSource, merge_polls

log = logging.getLogger(__name__)

__all__ = ["SensorError", "SensorSource", "merge_polls", "open_sources"]


def open_sources(use_lhm: bool = True,
                 calendar: dict | None = None) -> list[SensorSource]:
    """Open all available sensor sources.

    psutil comes first so LHM's better values (e.g. cpu.load) override it
    in merge_polls(). A missing/broken LHM setup degrades to psutil-only
    with a warning rather than failing. When `calendar` (the persisted
    settings dict) is given, the Google Calendar source is appended, degrading
    the same way if the libraries or credentials are missing.
    """
    from .psutil_src import PsutilSource

    sources: list[SensorSource] = [PsutilSource()]
    if use_lhm:
        try:
            from .lhm import LhmSource

            sources.append(LhmSource())
        except SensorError as exc:
            log.warning("LibreHardwareMonitor unavailable: %s", exc)
        except Exception as exc:
            log.warning("LibreHardwareMonitor failed to initialise: %s", exc)
    try:
        from .windows_src import WindowsSource

        sources.append(WindowsSource())
    except SensorError as exc:
        log.info("Windows desktop sensors unavailable: %s", exc)
    except Exception as exc:
        log.warning("Windows desktop sensors failed to initialise: %s", exc)
    try:
        from .rtss import RtssSource

        sources.append(RtssSource())
    except Exception as exc:
        log.warning("RTSS frame-rate source failed to initialise: %s", exc)
    if calendar:
        try:
            from .calendar import GoogleCalendarSource

            sources.append(GoogleCalendarSource(
                calendar_id=calendar.get("calendar_id", "primary"),
                max_events=calendar.get("max_events", 5),
                lookahead_days=calendar.get("lookahead_days", 14)))
        except SensorError as exc:
            log.warning("Google Calendar unavailable: %s", exc)
        except Exception as exc:
            log.warning("Google Calendar failed to initialise: %s", exc)
    return sources
