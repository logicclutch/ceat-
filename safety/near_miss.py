"""Rules for Check 3: near-misses between forklifts and people.

Everything here works on the floor map, so distances are in metres and
times are in seconds. A person is a spot (their feet). A forklift is a box
of the set length and width, turned the way it drives, just behind the
side the camera sees.
"""

import math
from collections import deque
from typing import NamedTuple

from safety.floor_map import Point

NEAR_MISS_PREFIX = "near-miss: "
# How often closest_gap looks ahead. At 5 m/s a gap can then be missed by 25 cm at most.
LOOK_STEP_SECONDS = 0.1


class NearSide(NamedTuple):
    """The side of a forklift the camera sees: the bottom edge of its box."""

    middle: Point  # the middle of that edge, on the floor
    away: Point  # a 1 m step on the floor, away from the camera


class Shape(NamedTuple):
    """A forklift on the floor: a box `length` long and `width` wide."""

    middle: Point
    along: Point  # a 1 m step the way it drives
    length: float
    width: float


class Paths:
    """Remembers where each tracked person or forklift was lately, to work out its speed.

    Speed is the move over the last `keep_seconds`, not between two checks,
    because boxes jump a little from one check to the next.
    """

    def __init__(self, keep_seconds: float):
        self.keep_seconds = keep_seconds
        self.spots: dict[int, deque[tuple[float, Point]]] = {}  # ID -> (seconds, spot)

    def add(self, item_id: int, seconds: float, spot: Point) -> None:
        path = self.spots.setdefault(item_id, deque())
        path.append((seconds, spot))
        while seconds - path[0][0] > self.keep_seconds:
            path.popleft()

    def speed(self, item_id: int) -> Point:
        """Metres per second along x and along y. (0, 0) until there are 2 spots."""
        (start, first), (end, last) = self.spots[item_id][0], self.spots[item_id][-1]
        if end <= start:
            return (0, 0)
        return ((last[0] - first[0]) / (end - start), (last[1] - first[1]) / (end - start))

    def forget(self, item_ids: list[int]) -> None:
        """Drop the people or forklifts the tracker has forgotten."""
        for item_id in item_ids:
            self.spots.pop(item_id, None)


def is_moving(speed: Point, min_speed: float) -> bool:
    return math.hypot(*speed) >= min_speed


def one_metre(step: Point) -> Point:
    """The same direction as `step`, but 1 m long. `step` must not be (0, 0)."""
    size = math.hypot(*step)
    return step[0] / size, step[1] / size


def forklift_shape(near: NearSide, speed: Point, length: float, width: float) -> Shape:
    """Where the forklift is on the floor, from the side the camera sees and its speed.

    Forklifts drive along their length, forwards or backwards, so the box is
    turned the way it drives. A forklift with no speed could face any way.
    It is taken to face away from the camera, which covers the most floor
    behind the side the camera sees.
    """
    along = one_metre(speed) if math.hypot(*speed) > 0 else near.away
    across = (-along[1], along[0])

    # How far the box reaches back from its side nearest the camera to its middle.
    # Facing away from the camera this is half its length, side-on half its width.
    reach_along = length * abs(along[0] * near.away[0] + along[1] * near.away[1])
    reach_across = width * abs(across[0] * near.away[0] + across[1] * near.away[1])
    reach = (reach_along + reach_across) / 2

    middle_x, middle_y = near.middle
    middle = (middle_x + near.away[0] * reach, middle_y + near.away[1] * reach)
    return Shape(middle, along, length, width)


def gap_to_shape(spot: Point, shape: Shape) -> float:
    """The shortest distance from a spot to any part of the forklift. 0 inside it."""
    offset_x = spot[0] - shape.middle[0]
    offset_y = spot[1] - shape.middle[1]
    along_x, along_y = shape.along

    # How far the spot is from the forklift's middle, along it and across it.
    ahead = offset_x * along_x + offset_y * along_y
    beside = offset_y * along_x - offset_x * along_y

    # How far the spot is past the forklift's ends and past its sides.
    past_end = max(0.0, abs(ahead) - shape.length / 2)
    past_side = max(0.0, abs(beside) - shape.width / 2)
    return math.hypot(past_end, past_side)


def closest_gap(
    person: Point, person_speed: Point, shape: Shape, forklift_speed: Point, look_ahead: float
) -> float:
    """The smallest gap now or within `look_ahead` seconds, if both keep going the same way."""
    # The person's speed as seen from the forklift. Moving only the person at
    # this speed gives the same gaps as moving both.
    seen_x = person_speed[0] - forklift_speed[0]
    seen_y = person_speed[1] - forklift_speed[1]

    smallest = gap_to_shape(person, shape)
    for step in range(1, round(look_ahead / LOOK_STEP_SECONDS) + 1):
        seconds = step * LOOK_STEP_SECONDS
        later = (person[0] + seen_x * seconds, person[1] + seen_y * seconds)
        smallest = min(smallest, gap_to_shape(later, shape))
    return smallest


def find_near_misses(
    feet: dict[int, Point],
    near_sides: dict[int, NearSide],
    people_paths: Paths,
    forklift_paths: Paths,
    rules: dict,
) -> tuple[dict[int, set[str]], dict[tuple[int, str], tuple[int, float]]]:
    """Find each person's near-misses in one check.

    A near-miss is a moving forklift closer than `near_metres` to a person,
    now or within `look_ahead_seconds`. A stopped forklift is not a danger.

    Returns two things:
      - each person's problems, e.g. {4: {"forklift 2"}}, for PersonRules,
      - for each (person ID, problem): the forklift ID and the gap in metres.
    """
    shapes = {}
    for forklift_id, near in near_sides.items():
        speed = forklift_paths.speed(forklift_id)
        if is_moving(speed, rules["forklift_moving_speed"]):
            shape = forklift_shape(near, speed, rules["forklift_length"], rules["forklift_width"])
            shapes[forklift_id] = (shape, speed)

    problems: dict[int, set[str]] = {}
    details: dict[tuple[int, str], tuple[int, float]] = {}
    for person_id, spot in feet.items():
        problems[person_id] = set()
        for forklift_id, (shape, forklift_speed) in shapes.items():
            gap = closest_gap(
                spot,
                people_paths.speed(person_id),
                shape,
                forklift_speed,
                rules["look_ahead_seconds"],
            )
            if gap < rules["near_metres"]:
                problem = f"forklift {forklift_id}"
                problems[person_id].add(problem)
                details[person_id, problem] = (forklift_id, gap)
    return problems, details
