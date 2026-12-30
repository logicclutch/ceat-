"""The simulated warehouse hall: its floor, walls and racks, and where the cameras hang.

The hall is 30 m along (x) and 20 m across (y). The floor has white tape
crosses every 4 m. Those are the spots the floor maps are marked on, like a
person would mark them with a tape measure in a real plant.
"""

import cv2
import numpy as np

from rig import Camera
from shapes import box

HALL = (30.0, 20.0)
WALL_HEIGHT = 7.0
PIXELS_PER_METRE = 60

# The restricted area: the battery charging bay. Floor metres, corners in order.
CHARGING_BAY = [(23.5, 13.0), (29.5, 13.0), (29.5, 19.5), (23.5, 19.5)]
# The main walkway, painted with yellow edge lines.
WALKWAY = (10.6, 12.4)  # from y to y

# Rack runs: (x from, x to, y of the near face, depth). Most of the floor is open.
RACK_RUNS = [(3.0, 20.5, 18.0, 1.1), (4.0, 11.5, 6.8, 2.2)]
BAY_LENGTH = 2.5
RACK_HEIGHT = 4.6

# Tape crosses every 4 m. Floor maps use the ones each camera sees well.
MARKS = [(float(x), float(y)) for x in range(2, 30, 4) for y in range(2, 20, 4)]

CAMERAS = [
    Camera("Sim hall NW", (0.5, 0.5, 7.0), (12.0, 9.0, 0.0)),
    Camera("Sim hall NE", (29.5, 0.5, 7.0), (18.0, 9.5, 0.0)),
    Camera("Sim hall S", (15.0, 19.5, 7.0), (15.0, 8.0, 0.0)),
]


def floor_texture(seed: int = 7) -> np.ndarray:
    """The floor seen from above: concrete, stains, walkway lines, tape crosses, the hatched bay."""
    rng = np.random.default_rng(seed)
    width, height = (int(side * PIXELS_PER_METRE) for side in HALL)
    noise = rng.normal(0, 1, (height // 8, width // 8)).astype(np.float32)
    noise = cv2.resize(cv2.GaussianBlur(noise, (0, 0), 2), (width, height), interpolation=cv2.INTER_CUBIC)
    fine = rng.normal(0, 4, (height, width)).astype(np.float32)
    grey = 150 + 9 * noise + fine
    floor = np.dstack([grey * 0.98, grey, grey * 1.02])

    def m(x, y):
        return int(x * PIXELS_PER_METRE), int(y * PIXELS_PER_METRE)

    # Slab joints every 6 m
    for x in np.arange(6, HALL[0], 6):
        cv2.line(floor, m(x, 0), m(x, HALL[1]), (118, 120, 122), 2)
    for y in np.arange(5, HALL[1], 5):
        cv2.line(floor, m(0, y), m(HALL[0], y), (118, 120, 122), 2)
    # Thin tyre streaks along the walkway
    for _ in range(60):
        x, y = rng.uniform(0, HALL[0]), rng.uniform(WALKWAY[0] - 1, WALKWAY[1] + 1)
        axes = (int(rng.uniform(60, 200)), int(rng.uniform(2, 5)))
        cv2.ellipse(floor, m(x, y), axes, rng.uniform(-4, 4), 0, 360, (132, 134, 135), -1)
    floor = cv2.GaussianBlur(floor, (0, 0), 1.5)

    yellow = (20, 200, 235)
    for y in WALKWAY:
        cv2.line(floor, m(1, y), m(29, y), yellow, 9)
    bay = np.array([m(x, y) for x, y in CHARGING_BAY], np.int32)
    hatch = floor.copy()
    for k in range(-40, 80):
        start = m(CHARGING_BAY[0][0] + k * 0.5, CHARGING_BAY[0][1])
        end = m(CHARGING_BAY[0][0] + k * 0.5 + 5, CHARGING_BAY[0][1] + 5)
        cv2.line(hatch, start, end, (30, 40, 200), 14)
    mask = np.zeros(floor.shape[:2], np.uint8)
    cv2.fillPoly(mask, [bay], 255)
    floor[mask > 0] = hatch[mask > 0]
    cv2.polylines(floor, [bay], True, yellow, 12)
    for x, y in MARKS:
        cv2.line(floor, m(x - 0.25, y), m(x + 0.25, y), (235, 235, 235), 6)
        cv2.line(floor, m(x, y - 0.25), m(x, y + 0.25), (235, 235, 235), 6)
    return np.clip(floor, 0, 255).astype(np.uint8)


def draw_floor(picture: np.ndarray, camera: Camera, texture: np.ndarray) -> None:
    """Lay the floor into the picture with the camera's exact floor homography."""
    to_metres = np.diag([1 / PIXELS_PER_METRE, 1 / PIXELS_PER_METRE, 1.0])
    homography = camera.floor_to_picture() @ to_metres
    cv2.warpPerspective(
        texture, homography, (camera.width, camera.height), picture,
        flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT,
    )


def walls():
    """The four walls, faces pointing into the hall, so the camera sees the inside."""
    length, width = HALL
    panel = (170, 160, 150)
    h = WALL_HEIGHT
    corners = [(0, 0), (length, 0), (length, width), (0, width)]
    faces = []
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        quad = np.array([(x1, y1, 0), (x1, y1, h), (x2, y2, h), (x2, y2, 0)], float)
        faces.append((quad, panel))
    return faces


def rack_bays():
    """Each rack bay is its own thing, so people walking between racks are drawn in order."""
    blue, orange = (150, 80, 20), (20, 110, 230)
    loads = [(70, 120, 170), (60, 140, 190), (90, 90, 95), (50, 110, 150)]
    rng = np.random.default_rng(3)
    bays = []
    for x_start, x_end, y_face, depth in RACK_RUNS:
        for x in np.arange(x_start, x_end - 0.1, BAY_LENGTH):
            faces = []
            yc = y_face + depth / 2
            for dx in (0.05, BAY_LENGTH - 0.05):
                for dy in (0.05, depth - 0.05):
                    faces += box((x + dx, y_face + dy, 0), (0.09, 0.09, RACK_HEIGHT), blue)
            for level in (0.15, 1.6, 3.05):
                for dy in (0.05, depth - 0.05):
                    faces += box((x + BAY_LENGTH / 2, y_face + dy, level), (BAY_LENGTH, 0.08, 0.12), orange)
                for slot in (0.65, 1.85):
                    if rng.random() < 0.85:
                        size = (1.0, depth * 0.85, rng.uniform(0.7, 1.15))
                        colour = loads[int(rng.integers(len(loads)))]
                        faces += box((x + slot, yc, level + 0.12), size, colour)
            bays.append(((x + BAY_LENGTH / 2, yc), faces))
    return bays
