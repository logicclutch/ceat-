"""Who is near a forklift, for the boxes on the forklift page.

The model finds forklifts and people. The page shows a person close to a
forklift in red, the driver in grey, and everyone else in green.

"Close" is measured in the picture only: nearer than one forklift's width.
That is a rough guide for watching the video. Real near-miss alerts measure
metres on the floor map and follow each person over time (forklift_check.py).
"""

import math

from safety.detector import Detection
from safety.forklift_check import is_riding

# A person nearer than this many forklift widths is "near" on the page.
NEAR_WIDTHS = 1.0


def gap_between(first: list, second: list) -> float:
    """The shortest distance between the edges of two boxes, 0 if they touch."""
    across = max(0, second[0] - first[2], first[0] - second[2])
    down = max(0, second[1] - first[3], first[1] - second[3])
    return math.hypot(across, down)


def mark_people(boxes: list[dict]) -> list[dict]:
    """Return one look's boxes with each person marked "driver" or "near"."""
    forklifts = [
        Detection(found["label"], found["score"], tuple(found["box"]))
        for found in boxes
        if found["label"] == "forklift"
    ]
    marked = []
    for found in boxes:
        if found["label"] != "person":
            marked.append(found)
        elif is_riding(tuple(found["box"]), forklifts):
            marked.append({**found, "driver": True})
        else:
            marked.append({**found, "near": is_near(found["box"], forklifts)})
    return marked


def is_near(box: list, forklifts: list[Detection]) -> bool:
    for forklift in forklifts:
        width = forklift.box[2] - forklift.box[0]
        if gap_between(box, list(forklift.box)) < width * NEAR_WIDTHS:
            return True
    return False


def mark_found(found: dict) -> dict:
    """A copy of forklift.json, or the live view's forklift part, with every look marked."""
    looks = [{"time": look["time"], "boxes": mark_people(look["boxes"])}
             for look in found["looks"]]
    return {**found, "looks": looks}
