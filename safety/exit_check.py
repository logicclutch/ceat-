"""Check 4: blocked fire exits, hydrants and emergency routes.

Run it from the Ceat folder:
    python3 -m safety.exit_check config/exit_check.toml

For each camera, once every 10 seconds:
  1. find the people, so they can be hidden. Someone walking past is not a blocked exit,
  2. compare the picture with the camera's clear photo, using SSIM,
  3. work out how much of each exit zone has changed,
  4. alert when a zone stays blocked for 9 of the last 10 minutes, once per block.

A camera needs exit zones and a clear photo first. Make both on the web page.
"""

import argparse
import logging
import threading
import tomllib
from pathlib import Path

import cv2
import numpy as np

from safety.blocked_rules import (
    BLOCKED_PREFIX,
    ZoneRules,
    changed_part,
    changed_spots,
    people_mask,
    whole_view_changed,
    zone_corners,
    zone_mask,
)
from safety.camera import loops_videos, read_frames
from safety.camera_keeper import keep_watching
from safety.camera_list import CameraList
from safety.camera_files import CameraFile
from safety.clear_photos import clear_photo_path, read_clear_photo, taken_at
from safety.detector import Detection, Detector, load_detector
from safety.events import EventLog

log = logging.getLogger(__name__)

ZONE_COLOUR = (0, 0, 255)  # red, in the BGR colour order OpenCV uses
PART_SETTINGS = ("changed_below", "blocked_part", "min_visible", "whole_view_limit")


def main() -> None:
    parser = argparse.ArgumentParser(description="Watch plant cameras for blocked fire exits.")
    parser.add_argument("settings", help="settings file, e.g. config/exit_check.toml")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s",
    )

    with open(args.settings, "rb") as file:
        settings = tomllib.load(file)
    check_settings(settings)

    model = settings["people_model"]
    detector = load_detector(model)
    zone_file = CameraFile(settings["exit_zones"]["path"])
    photo_folder = Path(settings["clear_photos"]["folder"])
    event_log = EventLog(settings["events"]["folder"])

    loop = loops_videos(settings)
    keep_watching(
        CameraList(settings["cameras"]["path"]),
        "exit",
        lambda camera, stop: watch_camera(
            camera, settings, detector, zone_file, photo_folder, event_log, stop, loop
        ),
    )


def check_settings(settings: dict) -> None:
    """Stop at the start, with a clear message, if the settings do not fit together."""
    if "person" not in settings["people_model"]["labels"]:
        raise ValueError("The people model labels must include 'person'.")

    rules = settings["rules"]
    if rules["seconds_between_checks"] <= 0:
        raise ValueError("seconds_between_checks must be more than 0.")
    for name in PART_SETTINGS:
        if not 0 < rules[name] <= 1:
            raise ValueError(f"{name} is a part from 0 to 1. It must be more than 0, at most 1.")
    if not 1 <= rules["needed_hits"] <= rules["window"]:
        raise ValueError(f"needed_hits must be from 1 to window ({rules['window']}).")


def watch_camera(
    camera: dict,
    settings: dict,
    detector: Detector,
    zone_file: CameraFile,
    photo_folder: Path,
    event_log: EventLog,
    stop: threading.Event | None = None,
    loop: bool = False,
) -> None:
    """Check one camera until its video ends or `stop` is set.

    With `loop`, a video file starts again at its end, so only `stop` ends it.
    """
    rules = settings["rules"]
    photo_path = clear_photo_path(photo_folder, camera["name"])
    zones = None
    photo_time = None
    clear = None
    masks = {}
    zone_rules = None
    view_changed = False

    log.info("Watching camera %s in %s.", camera["name"], camera["area"])
    for frame in read_frames(camera["source"], 1 / rules["seconds_between_checks"], stop, loop):
        picture = shrink(frame, rules["picture_width"])
        new_zones = zone_file.for_camera(camera["name"])
        new_photo_time = taken_at(photo_path)
        if new_zones != zones or new_photo_time != photo_time:
            # New zones or a new clear photo, saved on the web page. Start counting again.
            zones, photo_time = new_zones, new_photo_time
            clear = read_clear_photo(photo_path, picture.shape)
            masks = {zone["name"]: zone_mask(picture.shape, zone["points"]) for zone in zones}
            zone_rules = ZoneRules(rules["window"], rules["needed_hits"], rules["blocked_part"])
            log_what_is_checked(camera["name"], zones, clear)
        if not zones or clear is None:
            continue

        people = [item.box for item in detector.detect(picture) if item.label == "person"]
        hidden = people_mask(picture.shape, people)
        changed = changed_spots(clear, picture, rules["changed_below"])

        if whole_view_changed(changed, hidden, rules["whole_view_limit"]):
            if not view_changed:
                log.warning(
                    "Camera %s looks very different from its clear photo. The lights may be off, "
                    "or the camera moved. Its zones are not checked until this ends. "
                    "If the camera moved, take a new clear photo.",
                    camera["name"],
                )
            view_changed = True
            continue
        if view_changed:
            log.info("Camera %s looks like its clear photo again.", camera["name"])
            view_changed = False

        parts = {
            name: changed_part(changed, mask, hidden, rules["min_visible"])
            for name, mask in masks.items()
        }
        for name in zone_rules.check(parts):
            zone = next(zone for zone in zones if zone["name"] == name)
            save_blocked(event_log, camera, zone, parts[name], frame)
    if stop is None or not stop.is_set():  # a live camera ends only when stopped
        log.info("Video ended for camera %s.", camera["name"])


def shrink(frame: np.ndarray, width: int) -> np.ndarray:
    """Make the picture `width` pixels wide, keeping its shape. Smaller ones are left alone."""
    height, old_width = frame.shape[:2]
    if old_width <= width:
        return frame
    new_height = round(height * width / old_width)
    return cv2.resize(frame, (width, new_height), interpolation=cv2.INTER_AREA)


def log_what_is_checked(camera: str, zones: list[dict], clear: np.ndarray | None) -> None:
    if not zones:
        log.warning(
            "Camera %s has no exit zones yet, so it is not checked. Draw them on the web page.",
            camera,
        )
    elif clear is None:
        log.warning(
            "Camera %s has no clear photo yet, so it is not checked. "
            "Take one on the web page when its exits are clear.",
            camera,
        )
    else:
        log.info("Camera %s: checking %d exit zones against its clear photo.", camera, len(zones))


def save_blocked(
    event_log: EventLog, camera: dict, zone: dict, part: float, frame: np.ndarray
) -> None:
    """Save the alert. The photo shows the zone, and the score is how much of it is blocked."""
    label = f"{BLOCKED_PREFIX}{zone['name']}"
    corners = zone_corners(frame.shape, zone["points"])
    marked = frame.copy()
    cv2.polylines(marked, [corners], isClosed=True, color=ZONE_COLOUR, thickness=2)

    left, top, width, height = cv2.boundingRect(corners)
    box = Detection(label, part, (left, top, left + width, top + height))
    event_log.save(camera["name"], camera["area"], label, [box], marked)


if __name__ == "__main__":
    main()
