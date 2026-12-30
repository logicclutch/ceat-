"""Which exit zones are blocked, for the video on the exit page.

Check 4 (exit_check.py) looks at a camera every 10 seconds, and alerts only
when a zone stays blocked for minutes. The page shows the same rules second
by second instead: how much of each zone has changed since the clear photo,
and whether that is enough to count as blocked. People are found and left
out, like in Check 4.
"""

import json
import threading
from pathlib import Path

import cv2

from safety.blocked_rules import (
    changed_part,
    changed_spots,
    people_mask,
    whole_view_changed,
    zone_mask,
)
from safety.camera_files import load_lists
from safety.check_models import CheckModels
from safety.clear_photos import clear_photo_path, read_clear_photo, taken_at
from safety.exit_check import shrink
from safety.replay import DEFAULT_FRAME_RATE, LOOKS_PER_SECOND

NEEDS_SETUP = (
    "This camera needs an exit zone and a clear photo. Draw the zone and take "
    "the photo on the Cameras page, while the exit is clear."
)


def find_exit_looks(
    source: str,
    zones: list[dict],
    clear_photo: Path,
    detector,
    rules: dict,
    looks_per_second: float,
) -> dict:
    """Check a video file. Return {"width", "height", "looks"} for the page.

    Each look has its time, the people found, whether the whole view changed,
    and each zone's changed part (None when people hide it) and blocked state.
    """
    if not zones or not clear_photo.exists():
        return {"looks": [], "problem": NEEDS_SETUP}

    looks = []
    clear = None
    masks = {}
    for seconds, frame in timed_frames(source, looks_per_second):
        picture = shrink(frame, rules["picture_width"])
        if clear is None:
            clear = read_clear_photo(clear_photo, picture.shape)
            masks = {zone["name"]: zone_mask(picture.shape, zone["points"]) for zone in zones}
        looks.append(one_look(seconds, picture, clear, zones, masks, detector, rules))

    height, width = picture.shape[:2] if looks else (0, 0)
    return {"width": width, "height": height, "looks": looks}


def timed_frames(source: str, looks_per_second: float):
    """Give (time, frame) pairs, about `looks_per_second` of them per second of video.

    The time is when the frame starts, the same as the replay's boxes.
    """
    capture = cv2.VideoCapture(source)
    frame_rate = capture.get(cv2.CAP_PROP_FPS) or DEFAULT_FRAME_RATE
    given = 0
    frame_number = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        time = frame_number / frame_rate
        if given <= time * looks_per_second + 1e-6:  # time for the next look
            given += 1
            yield time, frame
        frame_number += 1
    capture.release()


def one_look(seconds, picture, clear, zones, masks, detector, rules) -> dict:
    people = [item for item in detector.detect(picture) if item.label == "person"]
    hidden = people_mask(picture.shape, [person.box for person in people])
    changed = changed_spots(clear, picture, rules["changed_below"])
    view_changed = whole_view_changed(changed, hidden, rules["whole_view_limit"])

    marked = []
    for zone in zones:
        part = None
        if not view_changed:
            part = changed_part(changed, masks[zone["name"]], hidden, rules["min_visible"])
        blocked = part is not None and part >= rules["blocked_part"]
        marked.append({"name": zone["name"], "points": zone["points"],
                       "part": None if part is None else round(part, 3), "blocked": blocked})

    boxes = [{"label": "person", "score": round(person.score, 2),
              "box": [int(value) for value in person.box]} for person in people]
    return {"time": round(seconds, 2), "boxes": boxes, "view_changed": bool(view_changed),
            "zones": marked}


class ExitLooks:
    """The exit page's looks for each camera, worked out once and kept.

    They are worked out again when the video, the camera's exit zones or its
    clear photo change.
    """

    def __init__(self, settings: dict):
        self.zones_path = Path(settings["exit_zones"]["path"])
        self.photo_folder = Path(settings["clear_photos"]["folder"])
        self.rules = settings["exit"]["rules"]
        self.models = CheckModels({"exit": settings["exit"]["model"]})
        self.kept: dict[str, tuple] = {}  # camera name -> (what it was worked out from, looks)
        self.lock = threading.Lock()  # one at a time: it reads the whole video

    def for_camera(self, camera: dict, version: str) -> dict:
        """`version` is the replay's version, which changes with the video."""
        name = camera["name"]
        zones = load_lists(self.zones_path).get(name, [])
        photo = clear_photo_path(self.photo_folder, name)
        made_from = (version, json.dumps(zones), taken_at(photo))
        with self.lock:
            if name in self.kept and self.kept[name][0] == made_from:
                return self.kept[name][1]
            detector = self.models.detector("exit")
            if detector is None:
                return {"looks": [], "problem": self.models.problems(["exit"])["exit"]}
            found = find_exit_looks(camera["source"], zones, photo, detector, self.rules,
                                    LOOKS_PER_SECOND)
            self.kept[name] = (made_from, found)
            return found
