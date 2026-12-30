"""Check 5's numbers: events by day, week, area, type and shift.

The web page and the audit reports both use these, so they always agree.
Each event is a dict from the event store.
"""

from collections import Counter
from datetime import date, datetime, timedelta

from safety.blocked_rules import BLOCKED_PREFIX
from safety.event_counts import HOURS_IN_A_DAY, KINDS, event_kind
from safety.near_miss import NEAR_MISS_PREFIX
from safety.ppe_rules import ZONE_PREFIX
from safety.shifts import Shift, shift_of

AVERAGE_DAYS = 7
# The 7-day average and the week-on-week change need the 7 days before the period too.
LOOK_BACK_DAYS = 7


def counted(events: list[dict], confirmed_only: bool) -> list[dict]:
    """False alarms never count. With `confirmed_only`, events not reviewed yet don't either."""
    wanted = ("confirmed",) if confirmed_only else ("confirmed", "new")
    return [event for event in events if event["review"] in wanted]


def review_counts(events: list[dict]) -> dict[str, int]:
    counts = Counter(event["review"] for event in events)
    return {review: counts[review] for review in ("new", "confirmed", "false_alarm")}


def alert_type(label: str) -> str:
    """The problem without the details that change: "near-miss: 1.2 m" is "near-miss"."""
    if label.startswith(NEAR_MISS_PREFIX):
        return "near-miss"
    if label.startswith(ZONE_PREFIX):
        return "in restricted area"
    if label.startswith(BLOCKED_PREFIX):
        return "blocked exit"
    return label


def day_of(event: dict) -> date:
    return datetime.fromisoformat(event["time"]).date()


def make_trends(events: list[dict], first_day: date, days: int, shifts: list[Shift]) -> dict:
    """All the numbers for the `days` days from `first_day`.

    `events` should also hold the 7 days before `first_day`. Those are only used
    for the 7-day average and the week-on-week change, not in the totals.
    """
    if days < AVERAGE_DAYS:
        raise ValueError(f"A period must be at least {AVERAGE_DAYS} days.")
    last_day = first_day + timedelta(days=days - 1)
    in_period = [event for event in events if first_day <= day_of(event) <= last_day]
    # Day by day, starting 7 days before the period.
    counts = count_by_day(events, first_day - timedelta(days=LOOK_BACK_DAYS), days + LOOK_BACK_DAYS)

    kinds = Counter(event_kind(event["label"]) for event in in_period)
    return {
        "first_day": first_day.isoformat(),
        "last_day": last_day.isoformat(),
        "total": len(in_period),
        "by_kind": {kind: kinds[kind] for kind in KINDS},
        "daily": daily_with_average(counts, first_day),
        "week_on_week": week_on_week(counts),
        "by_area": pareto(Counter(event["area"] for event in in_period)),
        "by_type": pareto(Counter(alert_type(event["label"]) for event in in_period)),
        "by_shift": count_by_shift(in_period, shifts, days),
        "by_week": count_by_week(in_period, first_day, last_day),
        "by_hour": count_by_hour_of_day(in_period),
        "by_weekday": count_by_weekday(in_period),
    }


def count_by_hour_of_day(events: list[dict]) -> dict[str, list[int]]:
    """For each group, the events in each hour of the day (00:00 to 23:00) over the period."""
    counts = {kind: [0] * HOURS_IN_A_DAY for kind in KINDS}
    for event in events:
        kind = event_kind(event["label"])
        if kind in counts:
            counts[kind][datetime.fromisoformat(event["time"]).hour] += 1
    return counts


def count_by_weekday(events: list[dict]) -> list[int]:
    """The events on each day of the week over the period, Monday first."""
    counts = [0] * 7
    for event in events:
        counts[day_of(event).weekday()] += 1
    return counts


def count_by_day(events: list[dict], first_day: date, days: int) -> list[int]:
    counts = [0] * days
    for event in events:
        index = (day_of(event) - first_day).days
        if 0 <= index < days:
            counts[index] += 1
    return counts


def daily_with_average(counts: list[int], first_day: date) -> list[dict]:
    """Each day of the period, with the average of it and the 6 days before it."""
    rows = []
    for index in range(LOOK_BACK_DAYS, len(counts)):
        last_7_days = counts[index - AVERAGE_DAYS + 1 : index + 1]
        day = first_day + timedelta(days=index - LOOK_BACK_DAYS)
        rows.append({
            "day": day.isoformat(),
            "count": counts[index],
            "average": round(sum(last_7_days) / AVERAGE_DAYS, 2),
        })
    return rows


def week_on_week(counts: list[int]) -> dict:
    """The last 7 days against the 7 days before them. No percent if those had nothing."""
    this_week = sum(counts[-7:])
    last_week = sum(counts[-14:-7])
    change = round((this_week - last_week) / last_week * 100) if last_week else None
    return {"this_week": this_week, "last_week": last_week, "change_percent": change}


def pareto(counts: dict[str, int]) -> list[dict]:
    """Biggest first, with each one's share and the running share, in percent.

    The running share shows how few areas or types make most of the events.
    """
    total = sum(counts.values())
    rows = []
    running = 0
    for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        running += count
        rows.append({
            "name": name,
            "count": count,
            "share": round(count / total * 100),
            "running_share": round(running / total * 100),
        })
    return rows


def count_by_shift(events: list[dict], shifts: list[Shift], days: int) -> list[dict]:
    """Events in each shift, and per shift worked and per hour worked.

    The rates let a long shift be compared fairly with a short one.
    """
    counts = Counter(shift_of(datetime.fromisoformat(e["time"]), shifts)[0] for e in events)
    return [
        {
            "name": shift.name,
            "start": shift.start.strftime("%H:%M"),
            "hours": shift.hours,
            "count": counts[shift.name],
            "per_shift": round(counts[shift.name] / days, 3),
            "per_hour": round(counts[shift.name] / (shift.hours * days), 3),
        }
        for shift in shifts
    ]


def count_by_week(events: list[dict], first_day: date, last_day: date) -> list[dict]:
    """Events in each week, Monday to Sunday. The first and last weeks may be part weeks."""
    counts = Counter(week_start(day_of(event)) for event in events)
    rows = []
    monday = week_start(first_day)
    while monday <= last_day:
        rows.append({"week": monday.isoformat(), "count": counts[monday]})
        monday += timedelta(days=7)
    return rows


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())
