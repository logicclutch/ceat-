"""Who is missing PPE, for the boxes on the PPE page.

The PPE model finds people, helmets, vests and bare heads. The page shows each
person's box in red with what they are missing, or in green when they wear
everything their area needs. It also draws the camera's restricted areas, and marks
anyone whose feet are inside one. It uses the same rules as Check 2 (ppe_check.py).
"""

from safety.detector import Detection
from safety.ppe_check import worn_by
from safety.ppe_rules import WornMemory
from safety.tracker import Tracker
from safety.zones import zones_at

# Bare heads help the model, but on the page their boxes hide the person's own box.
HIDDEN_LABELS = {"head"}


def mark_people(boxes: list[dict], required: list[str], min_height: int,
                zones: list[dict], size: tuple[int, int],
                tracker: Tracker, memory: WornMemory) -> list[dict]:
    """Return one look's boxes with each person marked.

    A person gets "missing", e.g. ["helmet", "vest"], or None when they are not
    checked: too small to see, no head seen, or their area needs nothing. They
    also get "zones": the restricted areas their feet are in. `size` is the picture's
    width and height, because zone points are parts of it. Items are kept and
    bare heads are left out. The tracker and memory carry over between looks,
    so PPE seen on someone in an earlier look still counts.
    """
    items = [
        Detection(found["label"], found["score"], tuple(found["box"]))
        for found in boxes
        if found["label"] != "person"
    ]
    people = [found for found in boxes if found["label"] == "person"]
    ids = iter(tracker.update([tuple(found["box"]) for found in people]))
    memory.forget(tracker.ended_ids)
    marked = []
    for found in boxes:
        if found["label"] == "person":
            missing = missing_items(found["box"], items, required, min_height,
                                    next(ids), memory)
            in_zones = zones_at(feet(found["box"], size), zones)
            marked.append({**found, "missing": missing, "zones": in_zones})
        elif found["label"] not in HIDDEN_LABELS:
            marked.append(found)
    return marked


def missing_items(box: list, items: list[Detection], required: list[str], min_height: int,
                  person_id: int, memory: WornMemory) -> list[str] | None:
    """The items one person is missing, in the area's order, or None if not checked."""
    worn = worn_by(tuple(box), items, min_height)
    if not required or worn is None:
        return None
    worn = memory.add(person_id, worn)
    return [name for name in required if name not in worn]


def feet(box: list, size: tuple[int, int]) -> tuple[float, float]:
    """Where a person stands, as parts of the picture: the middle of their box's bottom."""
    left, _, right, bottom = box
    width, height = size
    return ((left + right) / 2 / width, bottom / height)


def mark_found(found: dict, required: list[str], rules: dict, zones: list[dict]) -> dict:
    """A copy of ppe.json, or the live view's PPE part, with every look marked.

    `rules` are Check 2's rules: the smallest person and the tracker's settings.
    `zones` are the camera's restricted areas. They are sent too, so the page can draw them.
    """
    size = (found.get("width") or 1, found.get("height") or 1)
    tracker = Tracker(rules["track_max_move"], rules["track_forget_after"])
    memory = WornMemory()
    min_height = rules["min_person_height"]
    looks = [
        {"time": look["time"],
         "boxes": mark_people(look["boxes"], required, min_height, zones, size,
                              tracker, memory)}
        for look in found["looks"]
    ]
    return {**found, "looks": looks, "required": required, "zones": zones}
