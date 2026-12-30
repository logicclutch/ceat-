"""Floor maps for Check 3: turn a spot on a camera's picture into a spot on the floor.

On the web page, someone clicks at least 4 spots on the camera's picture,
like tile corners, and types where each one is on the floor: metres along
and across, measured with a tape from one starting corner. From these,
OpenCV works out a "homography": a formula that turns the flat floor in the
picture into a map seen from above.

Limits of this first build:
  - It only works for spots on the floor, in one flat area. A ramp or a
    loading dock needs its own map (plan, Check 3 step 4).
  - Lens bending is not corrected yet (plan step 3), so very wide lenses are
    less exact near the edges. The worst error shown after saving tells you.
"""

import math

import cv2
import numpy as np

MIN_POINTS = 4

Point = tuple[float, float]


def make_floor_map(points: list[dict]) -> np.ndarray:
    """Work out the 3 x 3 floor map from the marked points.

    Each point is {"picture": [x, y], "floor": [x, y]}: the picture spot as
    parts of the width and height (0 to 1), and the floor spot in metres.
    Raises ValueError, with a message for the person marking the points, if
    the points cannot make a map.
    """
    if len(points) < MIN_POINTS:
        raise ValueError(f"Mark at least {MIN_POINTS} floor points. There are {len(points)}.")

    picture = np.array([point["picture"] for point in points], dtype=np.float64)
    floor = np.array([point["floor"] for point in points], dtype=np.float64)
    floor_map, _ = cv2.findHomography(picture, floor)
    if floor_map is None:
        raise ValueError(
            "These points cannot make a floor map. Spread them out, not along one line."
        )

    # The map gives each spot a third number, w. On a good map, w has the same
    # sign for every spot on the floor. Mixed signs mean the map folds over
    # itself: two points have swapped floor numbers, or 3 are on one line.
    w = picture @ floor_map[2, :2] + floor_map[2, 2]
    if np.all(w < 0):
        floor_map = -floor_map  # the same map, but now w > 0 means "on the floor"
    elif not np.all(w > 0):
        raise ValueError(
            "These points do not fit together. Check each point's floor numbers, "
            "and do not put 3 points on one straight line."
        )
    return floor_map


def to_floor(floor_map: np.ndarray, point: Point) -> Point | None:
    """Where a spot on the picture is on the floor, in metres.

    None if the spot is above the floor's horizon, so it cannot be on the floor.
    """
    x, y, w = floor_map @ (point[0], point[1], 1.0)
    if w <= 0:
        return None
    return float(x / w), float(y / w)


def worst_error(floor_map: np.ndarray, points: list[dict]) -> float:
    """How far, in metres, the worst marked point lands from where it was measured.

    A few centimetres is normal. A big number means a point or a number is wrong.
    With exactly 4 points the map always fits them, so this is only a check from 5 up.
    """
    errors = []
    for point in points:
        x, y = to_floor(floor_map, point["picture"])
        errors.append(math.hypot(x - point["floor"][0], y - point["floor"][1]))
    return max(errors)
