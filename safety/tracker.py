"""Give each person the same ID from one check to the next.

A person in the new frame takes the ID of the closest person from the
last checks, if they are close enough. Distance is measured in body
heights, so it works the same for people near or far from the camera.
We check about 3 times a second, and in that time a walking person
moves less than half their height.
"""

import math

from safety.detector import Box


class Tracker:
    def __init__(self, max_move: float, forget_after: int):
        self.max_move = max_move  # in body heights, per check
        self.forget_after = forget_after  # checks in a row without seeing someone
        self.next_id = 1
        self.last_box: dict[int, Box] = {}
        self.missed: dict[int, int] = {}  # checks in a row each person was not seen
        self.ended_ids: list[int] = []  # people forgotten in the last update

    def update(self, boxes: list[Box]) -> list[int]:
        """Return a person ID for each box, in the same order as the boxes."""
        ids: list[int | None] = [None] * len(boxes)

        # List every close-enough pair, then match the closest pairs first.
        pairs = []
        for person_id, last_box in self.last_box.items():
            for index, box in enumerate(boxes):
                distance = move_distance(last_box, box)
                if distance <= self.max_move:
                    pairs.append((distance, person_id, index))

        matched_ids = set()
        for _, person_id, index in sorted(pairs):
            if person_id in matched_ids or ids[index] is not None:
                continue
            ids[index] = person_id
            matched_ids.add(person_id)

        self.ended_ids = []
        for person_id in list(self.last_box):
            if person_id in matched_ids:
                continue
            self.missed[person_id] += 1
            if self.missed[person_id] >= self.forget_after:
                del self.last_box[person_id]
                del self.missed[person_id]
                self.ended_ids.append(person_id)

        for index, box in enumerate(boxes):
            if ids[index] is None:
                ids[index] = self.next_id
                self.next_id += 1
            self.last_box[ids[index]] = box
            self.missed[ids[index]] = 0

        return ids


def move_distance(old_box: Box, new_box: Box) -> float:
    """How far the box centre moved, measured in body heights."""
    old_x, old_y = box_centre(old_box)
    new_x, new_y = box_centre(new_box)
    height = max(new_box[3] - new_box[1], 1)
    return math.hypot(new_x - old_x, new_y - old_y) / height


def box_centre(box: Box) -> tuple[float, float]:
    left, top, right, bottom = box
    return (left + right) / 2, (top + bottom) / 2
