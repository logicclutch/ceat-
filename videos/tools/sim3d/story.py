"""What happens in the simulated hall: who walks or drives where, and when.

Each actor follows a route: floor spots in metres, with the second it is at
each one. Between spots it moves in a straight line. The story is 60 seconds
long and loops, so every actor ends where it started.

Planned events, for the alerts:
  - 16 s to 30 s: Ravi walks into the battery charging bay (restricted area).
  - about 38 s:   Meena crosses the walkway just in front of the forklift (near-miss).
Everyone else is ordinary work, so the page also shows people tracked
calmly from one camera to the next.
"""

import math
from dataclasses import dataclass

from shapes import Look

LENGTH_SECONDS = 60.0

HI_VIS_YELLOW = Look((40, 230, 230), (60, 50, 45), (70, 70, 75), (110, 150, 200), (255, 255, 255))
HI_VIS_ORANGE = Look((20, 120, 250), (50, 45, 40), (60, 60, 60), (80, 120, 170), (0, 215, 255))
HI_VIS_GREEN = Look((60, 230, 160), (90, 70, 50), (150, 130, 120), (140, 180, 225), (255, 255, 255), 1.68)

Route = list[tuple[float, float, float]]  # (second, x, y)


@dataclass(frozen=True)
class Actor:
    name: str
    kind: str  # "person" or "forklift"
    route: Route
    look: Look | None = None


def loop(points: list[tuple[float, float]], start: float = 0.0, end: float = LENGTH_SECONDS) -> Route:
    """A route through the points and back to the first, at one steady speed."""
    closed = points + points[:1]
    lengths = [math.dist(a, b) for a, b in zip(closed, closed[1:])]
    total = sum(lengths)
    route, walked = [], 0.0
    for point, length in zip(closed, [0.0, *lengths]):
        walked += length
        route.append((start + (end - start) * walked / total, *point))
    return route


ACTORS = [
    # Walks the length of the walkway and back.
    Actor("Asha", "person", loop([(3.0, 10.0), (27.0, 10.0)]), HI_VIS_YELLOW),
    # A round of the open floor, through all three cameras' views.
    Actor("Joseph", "person", loop([(14.0, 4.0), (22.0, 4.0), (22.0, 15.5), (14.0, 15.5)]), HI_VIS_ORANGE),
    # Ravi goes into the charging bay, waits by a battery, and comes out.
    Actor("Ravi", "person", [
        (0.0, 16.0, 14.5), (12.0, 21.0, 14.5), (18.0, 25.0, 15.0),
        (22.0, 26.5, 16.5), (27.0, 26.5, 16.5), (31.0, 22.0, 15.5),
        (45.0, 18.0, 14.0), (60.0, 16.0, 14.5),
    ], HI_VIS_GREEN),
    # Meena crosses the walkway as the forklift comes along it.
    Actor("Meena", "person", [
        (0.0, 18.5, 4.5), (28.0, 18.5, 4.5), (36.0, 18.5, 9.0),
        (40.0, 18.5, 15.0), (50.0, 18.5, 15.0), (60.0, 18.5, 4.5),
    ], HI_VIS_ORANGE),
    # Picks from the low rack, moving along it slowly.
    Actor("Priya", "person", loop([(6.0, 5.6), (10.5, 5.6)]), HI_VIS_YELLOW),
    # The forklift drives down the walkway and back.
    Actor("Forklift 1", "forklift", [
        (0.0, 4.0, 11.5), (24.0, 26.0, 11.5), (31.0, 26.0, 11.5),
        (55.0, 4.0, 11.5), (60.0, 4.0, 11.5),
    ]),
]


def where(route: Route, second: float) -> tuple[float, float]:
    """The actor's floor spot at this second of the story."""
    second %= LENGTH_SECONDS
    for (t1, x1, y1), (t2, x2, y2) in zip(route, route[1:]):
        if t1 <= second <= t2:
            part = (second - t1) / (t2 - t1) if t2 > t1 else 0.0
            return x1 + part * (x2 - x1), y1 + part * (y2 - y1)
    return route[-1][1], route[-1][2]


def heading(route: Route, second: float, last: float = 0.0) -> float:
    """Which way the actor faces, in radians. Standing still keeps the last heading."""
    x1, y1 = where(route, second - 0.25)
    x2, y2 = where(route, second + 0.25)
    if math.hypot(x2 - x1, y2 - y1) < 0.05:
        return last
    return math.atan2(y2 - y1, x2 - x1)

