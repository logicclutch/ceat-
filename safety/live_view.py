"""Show live cameras on the check pages.

A live camera has no replay, so its check page asks for the newest picture
about twice a second. Opening an RTSP camera takes seconds, so while someone
watches, a reader thread keeps the camera open. The reader also runs the
fire model (Check 1) and the PPE model (Check 2) on each picture, for the
checks the camera has, so the page can draw the boxes and the fire and
smoke cards. A reader stops when nobody has asked for a while,
so a camera that nobody watches costs nothing.
"""

import base64
import logging
import threading
import time

import cv2
import numpy as np

from safety.camera import read_frames
from safety.camera_sources import source_type
from safety.check_models import BOX_CHECKS, CheckModels
from safety.detector import Detector
from safety.replay import boxes_for_page, find_alerts

LOOKS_PER_SECOND = 2
STOP_AFTER_SECONDS = 20  # nobody asked for this long, so the camera is closed
SLOW_SECONDS = 15  # still no picture after this long, so the page says so
HISTORY_SECONDS = 60  # the fire and smoke cards show the last minute
PICTURE_WIDTH = 1280  # wider pictures are made smaller before they are sent
JPEG_QUALITY = 80
SLOW = "No picture yet. Check that the camera is on and on the plant network."
NOT_READ = "Could not read the camera. Check its address on the Cameras page."
BROKEN = "The live view stopped because of an error. See the web page's log."

log = logging.getLogger(__name__)


class LiveViews:
    def __init__(self, models: dict, rules: dict):
        self.models = CheckModels(models)  # e.g. {"fire": ..., "ppe": ...} model settings
        self.rules = rules  # the fire check's [rules] settings
        self.lock = threading.Lock()
        self.readers: dict[str, Reader] = {}  # camera name -> its reader

    def newest(self, camera: dict) -> dict:
        """What the page shows for a live camera now. Starts its reader if needed."""
        with self.lock:
            reader = self.readers.get(camera["name"])
            if reader is None or reader.camera != camera or reader.unwatched():
                if reader is not None:
                    reader.stop.set()
                reader = Reader(camera, self._detectors(camera))
                self.readers[camera["name"]] = reader
                reader.start()
            reader.asked = time.monotonic()
        shown = reader.page(self.rules)
        problems = self.models.problems(camera["checks"])
        if problems:
            shown["problems"] = problems
        return shown

    def stop_all(self) -> None:
        with self.lock:
            for reader in self.readers.values():
                reader.stop.set()
            self.readers.clear()

    def _detectors(self, camera: dict) -> dict[str, Detector]:
        """The loaded detectors of the camera's checks that draw boxes, e.g. {"fire": ...}."""
        detectors = {}
        for check in BOX_CHECKS:
            if check in camera["checks"]:
                detector = self.models.detector(check)
                if detector is not None:
                    detectors[check] = detector
        return detectors


class Reader:
    """Keeps one camera open, with its newest picture and the looks of the last minute."""

    def __init__(self, camera: dict, detectors: dict[str, Detector]):
        self.camera = camera
        self.detectors = detectors
        self.stop = threading.Event()
        self.started = time.monotonic()
        self.asked = self.started  # when the page last asked for a picture
        self.lock = threading.Lock()
        self.picture = None  # the newest picture, as an address the page can show
        self.size = (0, 0)  # its width and height in the camera's own pixels
        self.looks: list[dict] = []  # {"time", "boxes": {check: boxes}} for the last minute
        self.problem = None  # why the camera could not be read

    def start(self) -> None:
        name = self.camera["name"]
        threading.Thread(target=self._read, name=f"live {name}", daemon=True).start()
        threading.Thread(target=self._stop_when_unwatched, name=f"live {name} timer",
                         daemon=True).start()

    def unwatched(self) -> bool:
        """Stopped because nobody watched. A reader that failed stays, to show why."""
        with self.lock:
            return self.stop.is_set() and self.problem is None

    def page(self, rules: dict) -> dict:
        with self.lock:
            picture, problem = self.picture, self.problem
            width, height = self.size
            looks = list(self.looks)
        if problem:
            return {"state": "failed", "text": problem}
        if picture is None:
            if time.monotonic() - self.started > SLOW_SECONDS:
                return {"state": "connecting", "text": SLOW}
            return {"state": "connecting"}

        shown = {"state": "live", "picture": picture}
        if self.detectors:
            shown["found"] = {}
        first = looks[0]["time"] if looks else 0
        for check in self.detectors:
            # The same shape as a replay's fire.json or ppe.json,
            # with times counted from the oldest look.
            check_looks = [{"time": round(look["time"] - first, 2), "boxes": look["boxes"][check]}
                           for look in looks]
            found = {
                "width": width,
                "height": height,
                "seconds": max(check_looks[-1]["time"], 1.0) if check_looks else 1.0,
                "looks": check_looks,
            }
            if check == "fire":
                found["alerts"] = find_alerts(check_looks, rules)
                found["rules"] = rules
            shown["found"][check] = found
        return shown

    def _stop_when_unwatched(self) -> None:
        while not self.stop.wait(1):
            if time.monotonic() - self.asked > STOP_AFTER_SECONDS:
                self.stop.set()

    def _read(self) -> None:
        source = self.camera["source"]
        try:
            # loop: a video file plays again at its end, like a camera that never stops.
            for frame in read_frames(source, LOOKS_PER_SECOND, self.stop, loop=True):
                self._add(frame)
        except (OSError, ValueError) as error:
            # A camera address can hold a password, so only a file's error is shown.
            self._failed(str(error) if source_type(source) == "file" else NOT_READ)
        except Exception:
            log.exception("The live view of camera %s stopped.", self.camera["name"])
            self._failed(BROKEN)
        finally:
            self.stop.set()

    def _add(self, frame: np.ndarray) -> None:
        now = time.monotonic()
        boxes = {check: boxes_for_page(detector.detect(frame))
                 for check, detector in self.detectors.items()}
        picture = jpeg_address(frame)
        height, width = frame.shape[:2]
        with self.lock:
            self.picture = picture
            self.size = (width, height)
            self.looks.append({"time": now, "boxes": boxes})
            while now - self.looks[0]["time"] > HISTORY_SECONDS:
                self.looks.pop(0)

    def _failed(self, text: str) -> None:
        log.error("Live view of camera %s: %s", self.camera["name"], text)
        with self.lock:
            self.problem = text


def jpeg_address(frame: np.ndarray) -> str:
    """The picture as a JPEG inside a data: address, made smaller if it is very wide."""
    height, width = frame.shape[:2]
    if width > PICTURE_WIDTH:
        new_height = round(height * PICTURE_WIDTH / width)
        frame = cv2.resize(frame, (PICTURE_WIDTH, new_height), interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise ValueError("Could not make a JPEG of the picture.")
    return "data:image/jpeg;base64," + base64.b64encode(jpeg.tobytes()).decode("ascii")
