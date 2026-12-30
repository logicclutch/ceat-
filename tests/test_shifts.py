from datetime import date, datetime, time

import pytest

from safety.shifts import Shift, make_shifts, shift_of

THREE_SHIFTS = [
    {"name": "B", "start": "14:00"},  # out of order on purpose
    {"name": "A", "start": "06:00"},
    {"name": "C", "start": "22:00"},
]


def test_shifts_are_sorted_and_run_until_the_next_one_starts():
    assert make_shifts(THREE_SHIFTS) == [
        Shift("A", time(6), 8.0),
        Shift("B", time(14), 8.0),
        Shift("C", time(22), 8.0),
    ]


def test_shifts_can_have_different_lengths():
    shifts = make_shifts([{"name": "Day", "start": "07:30"}, {"name": "Night", "start": "19:00"}])

    assert [shift.hours for shift in shifts] == [11.5, 12.5]


def test_one_shift_runs_all_day():
    assert make_shifts([{"name": "All", "start": "00:00"}]) == [Shift("All", time(0), 24.0)]


@pytest.mark.parametrize(
    "moment, expected",
    [
        (datetime(2026, 12, 24, 6, 0), ("A", date(2026, 12, 24))),
        (datetime(2026, 12, 24, 13, 59), ("A", date(2026, 12, 24))),
        (datetime(2026, 12, 24, 14, 0), ("B", date(2026, 12, 24))),
        (datetime(2026, 12, 24, 23, 30), ("C", date(2026, 12, 24))),
        # After midnight, the night shift is still the one that started the day before.
        (datetime(2026, 12, 25, 2, 0), ("C", date(2026, 12, 24))),
    ],
)
def test_shift_of(moment, expected):
    assert shift_of(moment, make_shifts(THREE_SHIFTS)) == expected


@pytest.mark.parametrize(
    "rows, message",
    [
        ([], "at least one"),
        ([{"name": "A"}], "start"),
        ([{"name": "A", "start": "6 am"}], "start"),
        ([{"start": "06:00"}], "name"),
        ([{"name": "", "start": "06:00"}], "name"),
        ([{"name": "A", "start": "06:00"}, {"name": "A", "start": "14:00"}], "same name"),
        ([{"name": "A", "start": "06:00"}, {"name": "B", "start": "06:00"}], "same time"),
    ],
    ids=["none", "no-start", "bad-start", "no-name", "empty-name", "same-name", "same-start"],
)
def test_bad_shifts_are_refused(rows, message):
    with pytest.raises(ValueError, match=message):
        make_shifts(rows)
