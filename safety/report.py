"""The Reports page: the numbers for one camera, check and period, and a CSV of its alerts.

Each event is a dict from the event store. The tiles and the date-wise table count every
alert with its review. The charts leave out false alarms, or count only confirmed alerts
if asked, like Trends.
"""

import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta

from safety.event_counts import HOURS_IN_A_DAY, KINDS, event_for_page, event_kind
from safety.shifts import Shift
from safety.trends import count_by_shift, counted, day_of, review_counts

LIST_LENGTH = 200  # the newest alerts shown in the report's table
CSV_COLUMNS = ["time", "camera", "area", "check", "label", "score", "review", "reviewed_by"]
# Excel runs a cell that starts with one of these as a formula.
FORMULA_STARTS = ("=", "+", "-", "@")


def chosen_events(events: list[dict], camera: str | None, kind: str | None) -> list[dict]:
    """The events of one camera and one check. None means all of them."""
    return [
        event
        for event in events
        if (camera is None or event["camera"] == camera)
        and (kind is None or event_kind(event["label"]) == kind)
    ]


def make_report(
    events: list[dict], first_day: date, days: int, shifts: list[Shift], confirmed_only: bool
) -> dict:
    """The report for the `days` days from `first_day`.

    `events` are the chosen events of only those days, oldest first.
    """
    shown = counted(events, confirmed_only)
    kinds = Counter(event_kind(event["label"]) for event in shown)
    cameras = Counter(event["camera"] for event in shown)
    return {
        "first_day": first_day.isoformat(),
        "last_day": (first_day + timedelta(days=days - 1)).isoformat(),
        "days": days,
        "totals": {"alerts": len(events), **review_counts(events)},
        "by_day": count_by_day(shown, first_day, days),
        "by_date": date_rows(events, first_day, days),
        "by_check": {kind: kinds[kind] for kind in KINDS},
        "by_hour": count_by_hour(shown),
        "by_camera": [{"name": name, "count": count} for name, count in cameras.most_common()],
        "by_shift": count_by_shift(shown, shifts, days),
        "events": [alert_for_list(event) for event in reversed(events[-LIST_LENGTH:])],
    }


def alert_for_list(event: dict) -> dict:
    """An alert for the report's table, with the check it belongs to."""
    return {**event_for_page(event), "check": event_kind(event["label"])}


def count_by_day(events: list[dict], first_day: date, days: int) -> list[dict]:
    counts = Counter(day_of(event) for event in events)
    every_day = [first_day + timedelta(days=index) for index in range(days)]
    return [{"day": day.isoformat(), "count": counts[day]} for day in every_day]


def date_rows(events: list[dict], first_day: date, days: int) -> list[dict]:
    """One row for each day: every alert, split by check and by review. Newest day first."""
    by_day = {first_day + timedelta(days=index): [] for index in range(days)}
    for event in events:
        if day_of(event) in by_day:
            by_day[day_of(event)].append(event)
    rows = []
    for day, day_events in sorted(by_day.items(), reverse=True):
        kinds = Counter(event_kind(event["label"]) for event in day_events)
        rows.append({
            "day": day.isoformat(),
            "alerts": len(day_events),
            **{kind: kinds[kind] for kind in KINDS},
            **review_counts(day_events),
        })
    return rows


def count_by_hour(events: list[dict]) -> list[int]:
    """Alerts in each hour of the day, over the whole period."""
    counts = [0] * HOURS_IN_A_DAY
    for event in events:
        counts[datetime.fromisoformat(event["time"]).hour] += 1
    return counts


def report_csv(events: list[dict]) -> str:
    """Every alert as one row, oldest first."""
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(CSV_COLUMNS)
    for event in events:
        row = [
            event["time"],
            event["camera"],
            event["area"],
            event_kind(event["label"]),
            event["label"],
            event["score"],
            event["review"],
            event["reviewed_by"] or "",
        ]
        writer.writerow([safe_cell(str(value)) for value in row])
    return text.getvalue()


def safe_cell(value: str) -> str:
    """A leading ' makes Excel show the text instead of running it as a formula."""
    return "'" + value if value.startswith(FORMULA_STARTS) else value
