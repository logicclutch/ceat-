"""Rules for Check 4: fire exits, hydrants and routes that stay blocked.

Each camera has a "clear" photo, taken when nothing was in the way. We compare
every new picture with it using SSIM, a score for how alike two pictures are
at each spot: 1 means the same. SSIM copes with light changes much better
than comparing pixels one by one.

Masks are True/False pictures, the same size as the camera picture.
"""

from collections import deque

import cv2
import numpy as np

from safety.detector import Box

BLOCKED_PREFIX = "blocked: "

# The usual SSIM settings: an 11 x 11 Gaussian window, and two small numbers
# that stop a division by almost zero on flat, dark parts of the picture.
SSIM_WINDOW = (11, 11)
SSIM_SIGMA = 1.5
SSIM_C1 = (0.01 * 255) ** 2
SSIM_C2 = (0.03 * 255) ** 2

# Gaps this small (in pixels) in an object's outline are closed before filling it in.
FILL_GAP = 15

# SSIM looks at a window around each spot, so a person lowers the score
# a few pixels outside their box too. Person boxes are grown by this much.
PEOPLE_MARGIN = SSIM_WINDOW[0] // 2


def ssim_map(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """The SSIM score at each spot of two grey pictures of the same size."""
    a = first.astype(np.float64)
    b = second.astype(np.float64)

    def blur(picture):
        return cv2.GaussianBlur(picture, SSIM_WINDOW, SSIM_SIGMA)

    mean_a, mean_b = blur(a), blur(b)
    spread_a = blur(a * a) - mean_a * mean_a
    spread_b = blur(b * b) - mean_b * mean_b
    together = blur(a * b) - mean_a * mean_b

    top = (2 * mean_a * mean_b + SSIM_C1) * (2 * together + SSIM_C2)
    bottom = (mean_a * mean_a + mean_b * mean_b + SSIM_C1) * (spread_a + spread_b + SSIM_C2)
    return top / bottom


def changed_spots(clear: np.ndarray, now: np.ndarray, changed_below: float) -> np.ndarray:
    """Mask of what changed since the clear photo. Both are colour pictures of the same size.

    SSIM only scores the outline of a plain object low, because its inside is as
    flat as the floor was. So we close small gaps in each outline and fill it in.
    """
    score = ssim_map(cv2.cvtColor(clear, cv2.COLOR_BGR2GRAY), cv2.cvtColor(now, cv2.COLOR_BGR2GRAY))
    changed = (score < changed_below).astype(np.uint8)

    closed = cv2.morphologyEx(changed, cv2.MORPH_CLOSE, np.ones((FILL_GAP, FILL_GAP), np.uint8))
    outlines, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(closed, outlines, -1, 1, cv2.FILLED)
    return closed.astype(bool)


def zone_corners(shape: tuple[int, ...], points: list[list[float]]) -> np.ndarray:
    """Turn a zone's points (parts of the width and height, 0 to 1) into pixels."""
    height, width = shape[:2]
    return np.array([[x * width, y * height] for x, y in points], dtype=np.int32)


def zone_mask(shape: tuple[int, ...], points: list[list[float]]) -> np.ndarray:
    filled = np.zeros(shape[:2], dtype=np.uint8)
    cv2.fillPoly(filled, [zone_corners(shape, points)], 1)
    return filled.astype(bool)


def people_mask(shape: tuple[int, ...], boxes: list[Box]) -> np.ndarray:
    hidden = np.zeros(shape[:2], dtype=bool)
    for left, top, right, bottom in boxes:
        top = max(top - PEOPLE_MARGIN, 0)
        left = max(left - PEOPLE_MARGIN, 0)
        hidden[top:bottom + PEOPLE_MARGIN, left:right + PEOPLE_MARGIN] = True
    return hidden


def changed_part(
    changed: np.ndarray, zone: np.ndarray, hidden: np.ndarray, min_visible: float
) -> float | None:
    """How much of the zone changed, from 0 to 1, counting only the part people do not hide.

    Returns None when people hide more than `min_visible` of the zone, because
    then we cannot tell.
    """
    zone_size = np.count_nonzero(zone)
    visible = zone & ~hidden
    visible_size = np.count_nonzero(visible)
    if zone_size == 0 or visible_size < min_visible * zone_size:
        return None
    return np.count_nonzero(changed & visible) / visible_size


def whole_view_changed(changed: np.ndarray, hidden: np.ndarray, limit: float) -> bool:
    """True when more than `limit` of the picture changed, not counting people.

    That is not a blocked exit. The lights went off, or the camera was moved.
    """
    visible = ~hidden
    if not visible.any():
        return False
    return np.count_nonzero(changed & visible) / np.count_nonzero(visible) > limit


class ZoneRules:
    """Decides when a zone has been blocked long enough to alert.

    A check counts as "blocked" when at least `blocked_part` of the zone changed.
    The zone turns blocked, and we alert once, when it was blocked in
    `needed_hits` of the last `window` checks. It turns clear again the same
    way: clear in `needed_hits` of the last `window` checks. Checks where people
    hide the zone are skipped.
    """

    def __init__(self, window: int, needed_hits: int, blocked_part: float):
        if not 1 <= needed_hits <= window:
            raise ValueError(f"needed_hits must be from 1 to window ({window}), not {needed_hits}")
        self.window = window
        self.needed_hits = needed_hits
        self.blocked_part = blocked_part
        self.history: dict[str, deque[bool]] = {}  # zone name -> blocked or not, in recent checks
        self.blocked: set[str] = set()  # zones we already alerted on

    def check(self, parts: dict[str, float | None]) -> list[str]:
        """Add one check: how much of each zone changed. Return the zones to alert on now."""
        alerts = []
        for name, part in parts.items():
            if part is None:
                continue
            history = self.history.setdefault(name, deque(maxlen=self.window))
            history.append(part >= self.blocked_part)
            blocked_count = sum(history)
            clear_count = len(history) - blocked_count

            if name not in self.blocked and blocked_count >= self.needed_hits:
                self.blocked.add(name)
                alerts.append(name)
            elif name in self.blocked and clear_count >= self.needed_hits:
                self.blocked.discard(name)
        return alerts
