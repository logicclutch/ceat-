"""The shift timetable, and which shift an event happened in.

Each shift runs from its start time until the next shift starts. A night
shift that runs past midnight belongs to the day it started on.
"""

from datetime import date, datetime, time, timedelta
from typing import NamedTuple

MINUTES_IN_A_DAY = 24 * 60


class Shift(NamedTuple):
    name: str
    start: time
    hours: float


def make_shifts(rows: list[dict]) -> list[Shift]:
    """Check the [[shifts]] settings, and return the shifts sorted by start time."""
    if not rows:
        raise ValueError('Add at least one [[shifts]] with a name and a start, e.g. "06:00".')

    starts = []
    for row in rows:
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Each shift needs a name. This one has none: {row}")
        try:
            start = time.fromisoformat(row["start"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f'Shift {name} needs a start time like "06:00".') from None
        starts.append((start, name))

    names = [name for _, name in starts]
    if len(set(names)) != len(names):
        raise ValueError("Two shifts have the same name.")
    if len({start for start, _ in starts}) != len(starts):
        raise ValueError("Two shifts start at the same time.")

    starts.sort()
    shifts = []
    for index, (start, name) in enumerate(starts):
        next_start = starts[(index + 1) % len(starts)][0]
        # One shift on its own gives 0 here, and runs all day.
        minutes = (minutes_of(next_start) - minutes_of(start)) % MINUTES_IN_A_DAY
        shifts.append(Shift(name, start, (minutes or MINUTES_IN_A_DAY) / 60))
    return shifts


def shift_of(moment: datetime, shifts: list[Shift]) -> tuple[str, date]:
    """The shift working at `moment`, and the day that shift started."""
    started = [shift for shift in shifts if shift.start <= moment.time()]
    if started:
        return started[-1].name, moment.date()
    # Before the first shift of the day starts, the last shift of the day before is working.
    return shifts[-1].name, moment.date() - timedelta(days=1)


def minutes_of(clock: time) -> int:
    return clock.hour * 60 + clock.minute
