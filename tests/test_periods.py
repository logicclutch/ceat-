from datetime import date

import pytest

from safety.periods import MAX_DAYS, chosen_period

TODAY = date(2026, 12, 28)


def test_without_dates_the_report_covers_the_last_days():
    assert chosen_period(7, None, None, TODAY) == (date(2026, 12, 22), 7)


def test_start_and_end_are_both_included():
    assert chosen_period(7, date(2026, 12, 1), date(2026, 12, 3), TODAY) == (date(2026, 12, 1), 3)
    assert chosen_period(7, TODAY, TODAY, TODAY) == (TODAY, 1)


@pytest.mark.parametrize(
    "start, end",
    [
        (date(2026, 12, 1), None),
        (None, date(2026, 12, 1)),
        (date(2026, 12, 5), date(2026, 12, 1)),
        (date(2026, 12, 1), date(2026, 12, 29)),
        (date(2025, 1, 1), TODAY),
    ],
    ids=["no-end", "no-start", "backwards", "future", "too-long"],
)
def test_bad_periods_are_refused(start, end):
    with pytest.raises(ValueError):
        chosen_period(7, start, end, TODAY)


def test_a_full_year_is_allowed():
    first = date(2025, 12, 28)
    assert chosen_period(7, first, TODAY, TODAY) == (first, MAX_DAYS)
