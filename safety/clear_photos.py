"""Clear photos for Check 4: one per camera, taken when its exits are clear.

The safety team takes them on the web page. Check 4 compares each new
camera picture with the camera's clear photo.
"""

import os
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from safety.camera_list import file_name


def clear_photo_path(folder: str | Path, camera: str) -> Path:
    return Path(folder) / f"{file_name(camera)}.jpg"


def save_clear_photo(path: Path, frame: np.ndarray) -> None:
    """Write to a temporary file first, so Check 4 never reads half a photo."""
    ok, jpeg = cv2.imencode(".jpg", frame)
    if not ok:
        raise ValueError("Could not save the picture as a JPEG.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(jpeg.tobytes())
    os.replace(temporary, path)


def read_clear_photo(path: Path, shape: tuple[int, ...]) -> np.ndarray | None:
    """The photo, resized to the camera pictures' shape. None if there is no photo yet."""
    photo = cv2.imread(str(path))
    if photo is None:
        return None
    height, width = shape[:2]
    return cv2.resize(photo, (width, height), interpolation=cv2.INTER_AREA)


def taken_at(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime)
    except FileNotFoundError:
        return None
