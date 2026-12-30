"""The days a report covers: the last few days, or a start and an end date."""

from datetime import date, timedelta

MAX_DAYS = 366


def chosen_period(days: int, start: date | None, end: date | None, today: date) -> tuple[date, int]:
    """The first day of the report and how many days it covers.

    With a start and an end date, the report covers those days, both included.
    Without them it covers the last `days` days, today included.
    """
    if start is None and end is None:
        return today - timedelta(days=days - 1), days
    if start is None or end is None:
        raise ValueError("Pick both a start date and an end date.")
    if start > end:
        raise ValueError("The start date is after the end date.")
    if end > today:
        raise ValueError("The end date is in the future.")
    length = (end - start).days + 1
    if length > MAX_DAYS:
        raise ValueError(f"A report can cover at most {MAX_DAYS} days.")
    return start, length
