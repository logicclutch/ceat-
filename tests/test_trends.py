from datetime import date, datetime, timedelta

import pytest

from safety.shifts import make_shifts
from safety.trends import (
    alert_type,
    count_by_shift,
    count_by_week,
    counted,
    make_trends,
    pareto,
    review_counts,
)

SHIFTS = make_shifts([
    {"name": "A", "start": "06:00"},
    {"name": "B", "start": "14:00"},
    {"name": "C", "start": "22:00"},
])
FIRST_DAY = date(2026, 12, 14)  # a Monday


def event(day, hour=10, area="Mixing", label="no helmet", review="new"):
    time = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)
    return {"time": time.isoformat(), "area": area, "label": label, "review": review}


def on_day(offset, **details):
    return event(FIRST_DAY + timedelta(days=offset), **details)


def test_false_alarms_never_count():
    events = [event(FIRST_DAY, review=review) for review in ("new", "confirmed", "false_alarm")]

    assert [e["review"] for e in counted(events, confirmed_only=False)] == ["new", "confirmed"]
    assert [e["review"] for e in counted(events, confirmed_only=True)] == ["confirmed"]


def test_review_counts():
    events = [event(FIRST_DAY, review=review) for review in ("new", "new", "false_alarm")]

    assert review_counts(events) == {"new": 2, "confirmed": 0, "false_alarm": 1}


@pytest.mark.parametrize(
    "label, expected",
    [
        ("near-miss: 1.2 m", "near-miss"),
        ("in restricted area: Press 4", "in restricted area"),
        ("blocked: Exit 1", "blocked exit"),
        ("no helmet", "no helmet"),
        ("smoke", "smoke"),
    ],
)
def test_alert_type_drops_the_details_that_change(label, expected):
    assert alert_type(label) == expected


def test_pareto_puts_the_biggest_first_with_running_shares():
    rows = pareto({"Curing": 1, "Mixing": 6, "Warehouse": 3})

    assert rows == [
        {"name": "Mixing", "count": 6, "share": 60, "running_share": 60},
        {"name": "Warehouse", "count": 3, "share": 30, "running_share": 90},
        {"name": "Curing", "count": 1, "share": 10, "running_share": 100},
    ]


def test_pareto_of_nothing_is_empty():
    assert pareto({}) == []


def test_count_by_shift_gives_rates_per_shift_and_per_hour():
    events = [on_day(0, hour=7), on_day(0, hour=8), on_day(1, hour=15), on_day(1, hour=23)]

    rows = count_by_shift(events, SHIFTS, days=2)

    assert [(row["name"], row["start"], row["hours"]) for row in rows] == [
        ("A", "06:00", 8.0),
        ("B", "14:00", 8.0),
        ("C", "22:00", 8.0),
    ]
    assert [row["count"] for row in rows] == [2, 1, 1]
    assert [row["per_shift"] for row in rows] == [1.0, 0.5, 0.5]
    assert [row["per_hour"] for row in rows] == [0.125, 0.062, 0.062]


def test_count_by_week_lists_every_week_even_with_no_events():
    # The period starts on a Wednesday, so the first week is the Monday before.
    first = FIRST_DAY + timedelta(days=2)
    events = [event(first), event(first + timedelta(days=13))]

    rows = count_by_week(events, first, first + timedelta(days=20))

    assert rows == [
        {"week": "2026-12-14", "count": 1},
        {"week": "2026-12-21", "count": 0},
        {"week": "2026-12-28", "count": 1},
        {"week": "2027-01-04", "count": 0},
    ]


def test_make_trends_counts_each_hour_of_the_day_and_each_weekday():
    events = [
        on_day(0, hour=9),                                # Monday, 09:00
        on_day(0, hour=9, label="in restricted area: Press 4"),      # Monday, 09:00
        on_day(2, hour=23, label="smoke"),                # Wednesday, 23:00
        on_day(-1, hour=9),                               # before the period: not counted
    ]

    trends = make_trends(events, FIRST_DAY, 7, SHIFTS)

    assert trends["by_hour"]["ppe"][9] == 1
    assert trends["by_hour"]["zone"][9] == 1
    assert trends["by_hour"]["fire"][23] == 1
    assert sum(sum(hours) for hours in trends["by_hour"].values()) == 3
    assert trends["by_weekday"] == [2, 0, 1, 0, 0, 0, 0]  # Monday first


def test_make_trends_counts_only_the_period_but_averages_over_the_days_before():
    # One event a day for the 7 days before the period, then two a day for 7 days.
    before = [on_day(offset) for offset in range(-7, 0)]
    during = [on_day(offset, area=area) for offset in range(7) for area in ("Mixing", "Curing")]

    trends = make_trends(before + during, FIRST_DAY, 7, SHIFTS)

    assert (trends["first_day"], trends["last_day"]) == ("2026-12-14", "2026-12-20")
    assert trends["total"] == 14
    assert trends["by_kind"]["ppe"] == 14
    assert trends["by_kind"]["fire"] == 0
    assert [row["count"] for row in trends["daily"]] == [2] * 7
    # Day 1 averages 6 days at 1 and itself at 2. Day 7 averages 7 days at 2.
    assert trends["daily"][0] == {"day": "2026-12-14", "count": 2, "average": round(8 / 7, 2)}
    assert trends["daily"][-1]["average"] == 2.0
    assert trends["week_on_week"] == {"this_week": 14, "last_week": 7, "change_percent": 100}
    assert [row["name"] for row in trends["by_area"]] == ["Curing", "Mixing"]  # a tie: by name
    assert trends["by_type"] == [
        {"name": "no helmet", "count": 14, "share": 100, "running_share": 100}
    ]
    assert [row["count"] for row in trends["by_shift"]] == [14, 0, 0]
    assert trends["by_week"] == [{"week": "2026-12-14", "count": 14}]


def test_no_change_percent_when_the_week_before_had_nothing():
    trends = make_trends([on_day(0)], FIRST_DAY, 7, SHIFTS)

    assert trends["week_on_week"] == {"this_week": 1, "last_week": 0, "change_percent": None}


def test_a_period_shorter_than_a_week_is_refused():
    with pytest.raises(ValueError, match="at least 7 days"):
        make_trends([], FIRST_DAY, 6, SHIFTS)
