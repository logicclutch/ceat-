"""Check 2: PPE and restricted areas.

Run it from the Ceat folder:
    python3 -m safety.ppe_check config/ppe_check.toml

For each camera, about 3 times a second:
  1. find the people and their PPE, with one model in one pass,
  2. give each person an ID that stays the same between checks,
  3. check if their feet are inside a restricted area,
  4. check their PPE: a helmet or vest is theirs when its centre is inside their box.
     Only people whose head is seen are judged, and PPE seen on someone once
     still counts while they are tracked (see ppe_rules.py),
  5. alert when a problem lasts, once per person per problem.
"""

import argparse
import logging
import threading
import tomllib

import numpy as np

from safety.camera import loops_videos, read_frames
from safety.camera_keeper import keep_watching
from safety.camera_list import CameraList
from safety.camera_files import CameraFile
from safety.detector import Box, Detection, Detector, load_detector
from safety.events import EventLog
from safety.ppe_rules import (
    WORN_AT,
    ZONE_PREFIX,
    PersonRules,
    WornMemory,
    head_seen,
    item_name,
    missing_ppe,
    worn_items,
)
from safety.tracker import Tracker
from safety.zones import zones_at

log = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Watch plant cameras for missing PPE and restricted areas."
    )
    parser.add_argument("settings", help="settings file, e.g. config/ppe_check.toml")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s",
    )

    with open(args.settings, "rb") as file:
        settings = tomllib.load(file)
    check_settings(settings)

    detector = load_detector(settings["model"])
    zone_file = CameraFile(settings["zones"]["path"])
    event_log = EventLog(settings["events"]["folder"])

    loop = loops_videos(settings)
    keep_watching(
        CameraList(settings["cameras"]["path"]),
        "ppe",
        lambda camera, stop: watch_camera(
            camera, settings, detector, zone_file, event_log, stop, loop
        ),
    )


def check_settings(settings: dict) -> None:
    """Stop at the start, with a clear message, if the settings do not fit together."""
    labels = settings["model"]["labels"]
    if "person" not in labels:
        raise ValueError("The model labels must include 'person'.")

    ppe_labels = {item_name(label) for label in labels}
    for area, items in settings["areas"].items():
        for item in items:
            if item not in WORN_AT:
                raise ValueError(
                    f"Area {area} needs '{item}', but the rules only know {sorted(WORN_AT)}."
                )
            if item not in ppe_labels:
                raise ValueError(f"Area {area} needs '{item}', but the PPE model cannot find it.")


def watch_camera(
    camera: dict,
    settings: dict,
    detector: Detector,
    zone_file: CameraFile,
    event_log: EventLog,
    stop: threading.Event | None = None,
    loop: bool = False,
) -> None:
    """Check one camera until its video ends or `stop` is set.

    With `loop`, a video file starts again at its end, so only `stop` ends it.
    """
    rules = settings["rules"]
    required_ppe = settings["areas"].get(camera["area"])
    if required_ppe is None:
        # The Cameras page stops this, but the camera list can be edited by hand.
        log.error(
            "Camera %s is in area %s, which has no PPE list under [areas]. Not checking it.",
            camera["name"],
            camera["area"],
        )
        return
    tracker = Tracker(rules["track_max_move"], rules["track_forget_after"])
    zone_rules = PersonRules(rules["zone_window"], rules["zone_needed_hits"])
    ppe_rules = PersonRules(rules["ppe_window"], rules["ppe_needed_hits"])
    worn_memory = WornMemory()

    log.info("Watching camera %s in %s.", camera["name"], camera["area"])
    for frame in read_frames(camera["source"], rules["checks_per_second"], stop, loop):
        found = detector.detect(frame)
        people = [thing for thing in found if thing.label == "person"]
        items = [thing for thing in found if thing.label != "person"]
        person_ids = tracker.update([person.box for person in people])
        zones = zone_file.for_camera(camera["name"])

        zone_problems = {}
        ppe_problems = {}
        for person_id, person in zip(person_ids, people):
            zone_problems[person_id] = find_zone_problems(person.box, frame, zones)
            worn = worn_by(person.box, items, rules["min_person_height"])
            if worn is None:  # too small, or no head seen: we cannot judge them
                ppe_problems[person_id] = set()
            else:
                worn = worn_memory.add(person_id, worn)
                ppe_problems[person_id] = missing_ppe(worn, required_ppe)

        alerts = zone_rules.check(zone_problems) + ppe_rules.check(ppe_problems)
        for person_id, problem in alerts:
            person = people[person_ids.index(person_id)]
            # The photo shows a box around just this person, labelled with the problem.
            marked = Detection(problem, person.score, person.box)
            event_log.save(camera["name"], camera["area"], problem, [marked], frame)

        zone_rules.forget(tracker.ended_ids)
        ppe_rules.forget(tracker.ended_ids)
        worn_memory.forget(tracker.ended_ids)
    if stop is None or not stop.is_set():  # a live camera ends only when stopped
        log.info("Video ended for camera %s.", camera["name"])


def find_zone_problems(box: Box, frame: np.ndarray, zones: list[dict]) -> set[str]:
    """Return {"in restricted area: <name>"} for each restricted area the person's feet are in."""
    frame_height, frame_width = frame.shape[:2]
    left, _, right, bottom = box
    feet = ((left + right) / 2 / frame_width, bottom / frame_height)
    return {ZONE_PREFIX + name for name in zones_at(feet, zones)}


def worn_by(box: Box, items: list[Detection], min_height: int) -> set[str] | None:
    """Return the PPE one person wears, e.g. {"helmet"}, or None if we cannot judge them.

    `items` are all the PPE and head boxes in the frame. A box is this person's
    when its centre is inside their box. People shorter than min_height pixels
    are too far away to see small items. People with no head seen may be cut
    off by the picture's edge, hidden, or not a person at all.
    """
    left, top, right, bottom = box
    height = bottom - top
    if height < min_height or right <= left:
        return None
    theirs = []
    for item in items:
        item_left, item_top, item_right, item_bottom = item.box
        centre_x = (item_left + item_right) / 2
        centre_y = (item_top + item_bottom) / 2
        if left <= centre_x <= right and top <= centre_y <= bottom:
            # Measure from the top of the person, the way the rules want.
            moved = (item_left, item_top - top, item_right, item_bottom - top)
            theirs.append(Detection(item.label, item.score, moved))
    if not head_seen(height, theirs):
        return None
    return worn_items(height, theirs)


if __name__ == "__main__":
    main()
