"""Check 3: forklift near-misses.

Run it from the Ceat folder:
    python3 -m safety.forklift_check config/forklift_check.toml

For each camera, about 8 times a second:
  1. find the forklifts and the people,
  2. give each one an ID that stays the same between checks,
  3. put them on the camera's floor map, in metres,
  4. work out their speeds from where they were over the last second,
     and turn each forklift's box on the floor the way it drives,
  5. flag a near-miss when a moving forklift is too close to a person,
     now or within the next moment if both keep going,
  6. alert when it is seen in 2 of the last 3 checks, once per person and forklift.

A camera needs a floor map first. Mark one on the web page.
"""

import argparse
import logging
import math
import threading
import tomllib

import numpy as np

from safety.camera import loops_videos, read_timed_frames
from safety.camera_keeper import keep_watching
from safety.camera_list import CameraList
from safety.camera_files import CameraFile
from safety.detector import Box, Detection, Detector, load_detector
from safety.events import EventLog
from safety.floor_map import Point, make_floor_map, to_floor
from safety.near_miss import NEAR_MISS_PREFIX, NearSide, Paths, find_near_misses, one_metre
from safety.ppe_rules import PersonRules
from safety.tracker import Tracker

log = logging.getLogger(__name__)

# The driver: a person whose feet are inside a forklift's box, higher than
# this part of the box's height above its bottom edge, is riding the forklift.
# Someone standing in front of the forks has their feet near the bottom edge.
RIDING_HEIGHT = 0.15

# A small step up the picture, as a part of its height. Where it lands on the
# floor shows which way is away from the camera.
AWAY_STEP = 0.01


def main() -> None:
    parser = argparse.ArgumentParser(description="Watch plant cameras for forklift near-misses.")
    parser.add_argument("settings", help="settings file, e.g. config/forklift_check.toml")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s",
    )

    with open(args.settings, "rb") as file:
        settings = tomllib.load(file)
    check_settings(settings)

    model = settings["model"]
    detector = load_detector(model)
    floor_file = CameraFile(settings["floor_maps"]["path"])
    event_log = EventLog(settings["events"]["folder"])

    loop = loops_videos(settings)
    keep_watching(
        CameraList(settings["cameras"]["path"]),
        "forklift",
        lambda camera, stop: watch_camera(
            camera, settings, detector, floor_file, event_log, stop, loop
        ),
    )


def check_settings(settings: dict) -> None:
    """Stop at the start, with a clear message, if the settings do not fit together."""
    for label in ("person", "forklift"):
        if label not in settings["model"]["labels"]:
            raise ValueError(f"The model labels must include '{label}'.")

    for size in ("forklift_length", "forklift_width"):
        if settings["rules"][size] <= 0:
            raise ValueError(f"{size} must be more than 0 metres. Measure your biggest forklift.")


def watch_camera(
    camera: dict,
    settings: dict,
    detector: Detector,
    floor_file: CameraFile,
    event_log: EventLog,
    stop: threading.Event | None = None,
    loop: bool = False,
) -> None:
    """Check one camera until its video ends or `stop` is set.

    With `loop`, a video file starts again at its end, so only `stop` ends it.
    """
    rules = settings["rules"]
    people_tracker = Tracker(rules["track_max_move"], rules["track_forget_after"])
    forklift_tracker = Tracker(rules["track_max_move"], rules["track_forget_after"])
    near_rules = PersonRules(rules["window"], rules["needed_hits"])
    people_paths = Paths(rules["speed_seconds"])
    forklift_paths = Paths(rules["speed_seconds"])
    floor_points = None
    floor_map = None

    log.info("Watching camera %s in %s.", camera["name"], camera["area"])
    frames = read_timed_frames(camera["source"], rules["checks_per_second"], stop, loop)
    for seconds, frame in frames:
        points = floor_file.for_camera(camera["name"])
        if points != floor_points:
            # A new floor map. Old spots were measured with the old one, so start fresh.
            floor_points = points
            floor_map = load_floor_map(camera["name"], points)
            people_paths = Paths(rules["speed_seconds"])
            forklift_paths = Paths(rules["speed_seconds"])
        if floor_map is None:
            continue

        found = detector.detect(frame)
        forklifts = [item for item in found if item.label == "forklift"]
        people = [
            item
            for item in found
            if item.label == "person" and not is_riding(item.box, forklifts)
        ]
        forklift_ids = forklift_tracker.update([forklift.box for forklift in forklifts])
        person_ids = people_tracker.update([person.box for person in people])

        size = (frame.shape[1], frame.shape[0])
        near_sides = {}
        for forklift_id, forklift in zip(forklift_ids, forklifts):
            near = near_side(forklift.box, size, floor_map)
            if near is not None:
                near_sides[forklift_id] = near
                forklift_paths.add(forklift_id, seconds, near.middle)
        feet = {}
        for person_id, person in zip(person_ids, people):
            spot = feet_on_floor(person.box, size, floor_map)
            if spot is not None:
                feet[person_id] = spot
                people_paths.add(person_id, seconds, spot)

        problems, details = find_near_misses(feet, near_sides, people_paths, forklift_paths, rules)
        for person_id, problem in near_rules.check(problems):
            forklift_id, gap = details[person_id, problem]
            person = people[person_ids.index(person_id)]
            forklift = forklifts[forklift_ids.index(forklift_id)]
            save_near_miss(event_log, camera, gap, person, forklift, frame)

        near_rules.forget(people_tracker.ended_ids)
        people_paths.forget(people_tracker.ended_ids)
        forklift_paths.forget(forklift_tracker.ended_ids)
    if stop is None or not stop.is_set():  # a live camera ends only when stopped
        log.info("Video ended for camera %s.", camera["name"])


def save_near_miss(
    event_log: EventLog,
    camera: dict,
    gap: float,
    person: Detection,
    forklift: Detection,
    frame: np.ndarray,
) -> None:
    """Save the alert. The photo has a box around the person and the forklift."""
    label = f"{NEAR_MISS_PREFIX}{gap:.1f} m"
    marked = [
        Detection(label, person.score, person.box),
        Detection(label, forklift.score, forklift.box),
    ]
    event_log.save(camera["name"], camera["area"], label, marked, frame)


def load_floor_map(camera: str, points: list[dict]) -> np.ndarray | None:
    """Make the camera's floor map, or log why there is none and return None."""
    if not points:
        log.warning(
            "Camera %s has no floor map yet, so it is not checked. Mark one on the web page.",
            camera,
        )
        return None
    try:
        return make_floor_map(points)
    except ValueError as error:
        log.error("Camera %s is not checked. Its floor map is not usable: %s", camera, error)
        return None


def is_riding(person: Box, forklifts: list[Detection]) -> bool:
    """True for the driver: feet inside a forklift's box, well above its bottom edge.

    This is a simple rule. Someone standing right beside the back of a forklift
    can look the same in the picture, and is then missed. The forklift outline
    model (plan step 6) will fix this.
    """
    feet_x = (person[0] + person[2]) / 2
    feet_y = person[3]
    for forklift in forklifts:
        left, top, right, bottom = forklift.box
        riding_line = bottom - (bottom - top) * RIDING_HEIGHT
        if left <= feet_x <= right and top <= feet_y <= riding_line:
            return True
    return False


def bottom_middle(box: Box, size: tuple[int, int]) -> tuple[float, float]:
    """The middle of the bottom edge of a box, as parts of the picture's width and height."""
    width, height = size
    left, _, right, bottom = box
    return (left + right) / 2 / width, bottom / height


def feet_on_floor(box: Box, size: tuple[int, int], floor_map: np.ndarray) -> Point | None:
    """The middle of the bottom of a person's box, on the floor."""
    return to_floor(floor_map, bottom_middle(box, size))


def near_side(box: Box, size: tuple[int, int], floor_map: np.ndarray) -> NearSide | None:
    """The side of a forklift nearest the camera, on the floor, and which way is away.

    The bottom edge of the box is the side nearest the camera, and up the
    picture is away from it. This is a guess. A forklift outline model
    (plan step 6) would give its real corners and fork tips.
    """
    x, y = bottom_middle(box, size)
    middle = to_floor(floor_map, (x, y))
    further = to_floor(floor_map, (x, y - AWAY_STEP))
    if middle is None or further is None:
        return None
    step = (further[0] - middle[0], further[1] - middle[1])
    if math.hypot(*step) == 0:
        return None
    return NearSide(middle, one_metre(step))


if __name__ == "__main__":
    main()
