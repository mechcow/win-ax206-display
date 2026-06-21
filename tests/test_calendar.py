"""Google Calendar parsing tests - pure functions, no network/credentials."""

from datetime import datetime, timedelta, timezone

from ax206panel.sensors.calendar import events_to_values, format_when

TZ = timezone(timedelta(hours=2))  # a fixed offset stands in for "local"
NOW = datetime(2026, 6, 21, 12, 0, tzinfo=TZ)


def at(hour, *, day=21, minute=0):
    return datetime(2026, 6, day, hour, minute, tzinfo=TZ)


def timed(summary, start, **extra):
    return {"summary": summary,
            "start": {"dateTime": start.isoformat()}, **extra}


def all_day(summary, date):
    return {"summary": summary, "start": {"date": date}}


def test_format_when_relative_labels():
    assert format_when(at(11), NOW, False) == "Now"        # earlier today
    assert format_when(at(14), NOW, False) == "Today 14:00"
    assert format_when(at(9, day=22), NOW, False) == "Tomorrow 09:00"
    # 23 Jun 2026 is a Tuesday -> weekday label within the week
    assert format_when(at(9, day=23), NOW, False) == "Tue 09:00"
    # more than a week out -> dated label
    assert format_when(at(9, day=30), NOW, False) == "Tue 30 Jun 09:00"


def test_format_when_all_day():
    assert format_when(at(0, day=21), NOW, True) == "Today"
    assert format_when(at(0, day=22), NOW, True) == "Tomorrow"
    assert format_when(at(0, day=25), NOW, True) == "Thu 25 Jun"


def test_events_to_values_flat_keys():
    items = [
        timed("Standup", at(14), location="Room 1"),
        all_day("Holiday", "2026-06-22"),
    ]
    values = events_to_values(items, NOW, max_events=5)

    assert values["calendar.count"] == 2.0
    assert values["calendar.event0.title"] == "Standup"
    assert values["calendar.event0.time"] == "14:00"
    assert values["calendar.event0.when"] == "Today 14:00"
    assert values["calendar.event0.date"] == "Sun 21 Jun"
    assert values["calendar.event0.location"] == "Room 1"

    assert values["calendar.event1.title"] == "Holiday"
    assert values["calendar.event1.time"] == "All day"
    assert values["calendar.event1.when"] == "Tomorrow"
    # no location key when the event has none
    assert "calendar.event1.location" not in values


def test_events_to_values_truncates_and_defaults():
    items = [timed(None, at(8)) for _ in range(5)]  # no summaries
    values = events_to_values(items, NOW, max_events=2)
    assert values["calendar.count"] == 2.0           # capped at max_events
    assert values["calendar.event0.title"] == "(busy)"
    assert "calendar.event2.title" not in values


def test_events_to_values_skips_bad_event():
    items = [{"summary": "broken", "start": {}}, timed("Good", at(15))]
    values = events_to_values(items, NOW, max_events=5)
    assert values["calendar.count"] == 2.0
    # the unparseable event is skipped, but the good one still renders
    assert values.get("calendar.event1.title") == "Good"
    assert "calendar.event0.title" not in values


def test_events_to_values_empty():
    assert events_to_values([], NOW, max_events=5) == {"calendar.count": 0.0}
