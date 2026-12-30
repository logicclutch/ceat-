"""Restricted areas: shapes drawn around machines on each camera's picture.

Zones are drawn on the web page and kept in a JSON file (see camera_files.py).
Points are parts of the picture's width and height, from 0 to 1, so the
zones still fit if a camera's resolution changes.
"""

import cv2
import numpy as np


def zones_at(point: tuple[float, float], zones: list[dict]) -> list[str]:
    """Return the names of the zones the point is in. A point on the edge counts."""
    names = []
    for zone in zones:
        shape = np.array(zone["points"], dtype=np.float32)
        if cv2.pointPolygonTest(shape, point, False) >= 0:
            names.append(zone["name"])
    return names
