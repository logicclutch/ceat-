"""Save each alert in the event store, with a photo for each new event."""

import logging
import re
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from safety.detector import Box, Detection
from safety.event_store import EventStore

log = logging.getLogger(__name__)

# Box colours are in BGR, the colour order OpenCV uses.
BOX_COLOURS = {"fire": (0, 0, 255), "smoke": (0, 165, 255), "steam": (200, 200, 200)}
OTHER_COLOUR = (40, 90, 255)  # Check 2 alerts, e.g. "no helmet"
LINE_WIDTH = 2


class EventLog:
    """Writes alerts to a folder. Safe to use from several camera threads at once."""

    def __init__(self, folder: str | Path):
        self.store = EventStore(folder)
        self.photo_folder = Path(folder) / "photos"
        self.photo_folder.mkdir(parents=True, exist_ok=True)

    def save(
        self,
        camera: str,
        area: str,
        label: str,
        detections: list[Detection],
        frame: np.ndarray,
    ) -> None:
        """Save one alert. `detections` with the alert's label say where it happened."""
        now = datetime.now()
        matching = [d for d in detections if d.label == label]
        score = max(d.score for d in matching)
        spot = bottom_middle(matching[0].box, frame.shape)

        event_id = self.store.add(now, camera, area, label, score, spot)
        if event_id is None:
            log.warning(
                "ALERT: %s on camera %s (%s), score %.2f. Same event as before.",
                label, camera, area, score,
            )
            return

        photo = self._save_photo(now, camera, label, detections, frame)
        if photo:
            self.store.set_photo(event_id, photo)
        log.warning(
            "ALERT: %s on camera %s (%s), score %.2f. Photo: %s",
            label, camera, area, score, photo,
        )

    def _save_photo(
        self,
        now: datetime,
        camera: str,
        label: str,
        detections: list[Detection],
        frame: np.ndarray,
    ) -> str:
        """Save the frame with boxes drawn on it. Return its path, or "" if it failed."""
        # Microseconds in the name keep two photos in the same second apart.
        photo_name = f"{now:%Y%m%d-%H%M%S-%f}-{safe_name(camera)}-{safe_name(label)}.jpg"
        photo_path = self.photo_folder / photo_name
        if not cv2.imwrite(str(photo_path), draw_boxes(frame, detections)):
            log.error("Could not save photo %s", photo_path)
            return ""
        return str(photo_path)


def bottom_middle(box: Box, frame_shape: tuple) -> tuple[float, float]:
    """Where a box touches the floor, as parts of the picture's width and height (0 to 1)."""
    height, width = frame_shape[:2]
    left, _, right, bottom = box
    return round((left + right) / 2 / width, 4), round(bottom / height, 4)


def safe_name(text: str) -> str:
    """Make text safe for a file name: "in restricted area: ../Mixer 1" becomes
    "in_restricted_area_Mixer_1"."""
    return re.sub(r"[^A-Za-z0-9-]+", "_", text).strip("_")


def draw_boxes(frame: np.ndarray, detections: list[Detection]) -> np.ndarray:
    """Return a copy of the frame with a labelled box around each detection."""
    photo = frame.copy()
    for detection in detections:
        colour = BOX_COLOURS.get(detection.label, OTHER_COLOUR)
        left, top, right, bottom = detection.box
        text = f"{detection.label} {detection.score:.2f}"
        text_position = (left, max(top - 5, 15))
        cv2.rectangle(photo, (left, top), (right, bottom), colour, LINE_WIDTH)
        cv2.putText(photo, text, text_position, cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
    return photo
