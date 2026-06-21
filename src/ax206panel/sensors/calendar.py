"""Google Calendar sensor source: upcoming events as flat string keys.

The Google API call lives on a background refresh thread; poll() only hands
back the most recent snapshot, so the 1 Hz sensor loop never blocks on the
network (same approach as psutil's cached IP lookup).

Emits:
  calendar.count            number of upcoming events (float)
  calendar.status           "ok" or an error string
  calendar.event{i}.title   event summary
  calendar.event{i}.when    relative label, e.g. "Today 14:00", "Tomorrow 09:00"
  calendar.event{i}.time    "14:00" or "All day"
  calendar.event{i}.date    "Mon 23 Jun"
  calendar.event{i}.location  (only when the event has one)

`format_when` and `events_to_values` are pure functions (no network, no
credentials) so they can be unit-tested directly against sample event dicts.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from .. import google_auth
from .base import SensorError, SensorSource

log = logging.getLogger(__name__)

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _parse_start(node: dict, tz):
    """(datetime, all_day) from a Google event start node, in local tz."""
    if "dateTime" in node:
        raw = node["dateTime"].replace("Z", "+00:00")  # RFC3339 -> isoformat
        return datetime.fromisoformat(raw).astimezone(tz), False
    return datetime.fromisoformat(node["date"]).replace(tzinfo=tz), True


def format_when(start: datetime, now: datetime, all_day: bool) -> str:
    """Human, relative label for an event start time."""
    days = (start.date() - now.date()).days
    if all_day:
        if days == 0:
            return "Today"
        if days == 1:
            return "Tomorrow"
        return start.strftime("%a %d %b")
    clock = start.strftime("%H:%M")
    if days == 0:
        return "Now" if start <= now else f"Today {clock}"
    if days == 1:
        return f"Tomorrow {clock}"
    if 1 < days < 7:
        return f"{WEEKDAYS[start.weekday()]} {clock}"
    return f"{start.strftime('%a %d %b')} {clock}"


def events_to_values(items: list[dict], now: datetime,
                     max_events: int) -> dict[str, float | str]:
    """Convert raw Google `events.list` items into flat calendar.* keys.
    `now` must be timezone-aware (its tzinfo is the display timezone)."""
    tz = now.tzinfo
    shown = items[:max_events]
    out: dict[str, float | str] = {"calendar.count": float(len(shown))}
    for i, ev in enumerate(shown):
        try:
            start, all_day = _parse_start(ev.get("start", {}), tz)
        except (KeyError, ValueError) as exc:
            log.warning("skipping unparseable event %r: %s",
                        ev.get("summary"), exc)
            continue
        out[f"calendar.event{i}.title"] = ev.get("summary") or "(busy)"
        out[f"calendar.event{i}.when"] = format_when(start, now, all_day)
        out[f"calendar.event{i}.time"] = "All day" if all_day \
            else start.strftime("%H:%M")
        out[f"calendar.event{i}.date"] = start.strftime("%a %d %b")
        if ev.get("location"):
            out[f"calendar.event{i}.location"] = ev["location"]
    return out


class GoogleCalendarSource(SensorSource):
    name = "gcal"

    def __init__(self, calendar_id: str = "primary", max_events: int = 5,
                 lookahead_days: int = 14, refresh_interval: float = 300.0):
        self.calendar_id = calendar_id
        self.max_events = int(max_events)
        self.lookahead_days = int(lookahead_days)
        self.refresh_interval = float(refresh_interval)

        try:
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise SensorError("Google API libraries not installed - run "
                              "'pip install -e \".[google]\"' from the repo "
                              "root (see README)") from exc
        try:
            creds = google_auth.get_credentials([google_auth.CALENDAR_READONLY],
                                                allow_interactive=False)
        except google_auth.GoogleAuthError as exc:
            raise SensorError(str(exc)) from exc
        self._service = build("calendar", "v3", credentials=creds,
                              cache_discovery=False)

        self._lock = threading.Lock()
        self._values: dict[str, float | str] = {"calendar.count": 0.0,
                                                 "calendar.status": "starting"}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="gcal",
                                        daemon=True)
        self._refresh()          # prime the first snapshot synchronously
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.refresh_interval):
            self._refresh()

    def _refresh(self) -> None:
        try:
            now = datetime.now(timezone.utc)
            resp = self._service.events().list(
                calendarId=self.calendar_id,
                timeMin=now.isoformat(),
                timeMax=(now + timedelta(days=self.lookahead_days)).isoformat(),
                singleEvents=True,        # expand recurring events server-side
                orderBy="startTime",
                maxResults=max(self.max_events, 1),
            ).execute()
            values = events_to_values(resp.get("items", []),
                                      now.astimezone(), self.max_events)
            values["calendar.status"] = "ok"
            with self._lock:
                self._values = values
        except Exception as exc:
            log.warning("calendar refresh failed: %s", exc)
            with self._lock:
                self._values = {**self._values, "calendar.status": f"error: {exc}"}

    def poll(self) -> dict[str, float | str]:
        with self._lock:
            return dict(self._values)

    def close(self) -> None:
        self._stop.set()
