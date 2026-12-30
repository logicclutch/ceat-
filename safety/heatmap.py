"""Draw where events happened on a camera's picture, as a heatmap.

Each event has a spot: where its box touched the floor, as parts of the
picture's width and height. Places with many events glow red, places with a
few glow blue, and places with none are left as they are.
"""

import cv2
import numpy as np

# How far each spot's glow spreads, as a part of the picture's width.
SPREAD = 0.04
MOST_COLOUR = 0.6  # the hottest place is 60% colour and 40% picture


def draw_heatmap(picture: np.ndarray, spots: list[tuple[float, float]]) -> np.ndarray:
    """Return a copy of the picture with the heat drawn on it."""
    if not spots:
        return picture.copy()

    height, width = picture.shape[:2]
    heat = np.zeros((height, width), dtype=np.float32)
    for x, y in spots:
        column = min(int(x * width), width - 1)
        row = min(int(y * height), height - 1)
        heat[row, column] += 1
    heat = cv2.GaussianBlur(heat, (0, 0), sigmaX=width * SPREAD)
    heat /= heat.max()

    colours = cv2.applyColorMap((heat * 255).astype(np.uint8), cv2.COLORMAP_JET)
    amount = (heat * MOST_COLOUR)[:, :, np.newaxis]
    mixed = picture * (1 - amount) + colours * amount
    return mixed.round().astype(np.uint8)
