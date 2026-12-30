"""Check 1: watch plant cameras for smoke and fire.

Run it from the Ceat folder:
    python3 -m safety.fire_check config/fire_check.toml

The cameras come from the camera list, which the Cameras page edits.
Each camera runs in its own thread. All cameras share one model.
"""

import argparse
import logging
import threading
import tomllib

from safety.camera import loops_videos, read_frames
from safety.camera_keeper import keep_watching
from safety.camera_list import CameraList
from safety.detector import Detector, load_detector
from safety.events import EventLog
from safety.fire_rules import rules_from_settings

log = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Watch plant cameras for smoke and fire.")
    parser.add_argument("settings", help="settings file, e.g. config/fire_check.toml")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s",
    )

    with open(args.settings, "rb") as file:
        settings = tomllib.load(file)

    model = settings["model"]
    detector = load_detector(model)
    event_log = EventLog(settings["events"]["folder"])

    loop = loops_videos(settings)
    keep_watching(
        CameraList(settings["cameras"]["path"]),
        "fire",
        lambda camera, stop: watch_camera(
            camera, settings["rules"], detector, event_log, stop, loop
        ),
    )


def watch_camera(
    camera: dict,
    rules: dict,
    detector: Detector,
    event_log: EventLog,
    stop: threading.Event | None = None,
    loop: bool = False,
) -> None:
    """Check one camera until its video ends or `stop` is set.

    With `loop`, a video file starts again at its end, so only `stop` ends it.
    """
    fire_rules = rules_from_settings(rules)

    log.info("Watching camera %s in %s.", camera["name"], camera["area"])
    for frame in read_frames(camera["source"], rules["checks_per_second"], stop, loop):
        detections = detector.detect(frame)
        for label in fire_rules.check(detections):
            event_log.save(camera["name"], camera["area"], label, detections, frame)
    if stop is None or not stop.is_set():  # a live camera ends only when stopped
        log.info("Video ended for camera %s.", camera["name"])


if __name__ == "__main__":
    main()
