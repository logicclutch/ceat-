"""One fire placed in the picture: when it lights, how it grows, where it sits."""

import math
from dataclasses import dataclass

import cv2
import numpy as np

from embers import Embers
from fluid import FireSim
from look import flame_light, light_spread

BASE_CELLS = 20      # grid cells across the burning strip
GRID_WIDTH = 90      # grid cells across the whole fire
MAX_GRID_HEIGHT = 170
STEPS_PER_FRAME = 2
POWER_SCALE = 1.0 / 900.0  # turns the flame's total glow into roughly 0 to 1


@dataclass(frozen=True)
class Spot:
    x: float            # middle of the burning strip, in output pixels
    y: float            # floor line of the fire, in output pixels
    base: float         # width of the burning strip, in output pixels
    lights_at: float    # seconds into the video
    grows_for: float    # seconds from a small flame to full size
    seed: int


class Fire:
    def __init__(self, spot: Spot, frame_shape: tuple):
        self.spot = spot
        self.cell = spot.base / BASE_CELLS
        grid_height = min(math.ceil(spot.y / self.cell), MAX_GRID_HEIGHT)
        self.sim = FireSim(GRID_WIDTH, grid_height, spot.seed)
        self.embers = Embers(spot.seed + 1)
        self.left = round(spot.x - GRID_WIDTH * self.cell / 2)
        self.top = round(spot.y - grid_height * self.cell)
        self.size = (round(GRID_WIDTH * self.cell), round(spot.y) - self.top)
        self.spread = light_spread(frame_shape, spot.x, spot.y - 0.6 * spot.base, 2.8 * spot.base)
        self.edge_fade = soft_edges(self.size)
        self.power = 0.0

    def growth(self, time: float) -> float:
        """0 before it lights, then a smooth rise to 1."""
        if time < self.spot.lights_at:
            return 0.0
        share = min((time - self.spot.lights_at) / self.spot.grows_for, 1.0)
        return 0.25 + 0.75 * share * share * (3 - 2 * share)

    def update(self, time: float, dt: float) -> None:
        grown = self.growth(time)
        base_cells = BASE_CELLS * (0.35 + 0.65 * grown)
        for _ in range(STEPS_PER_FRAME):
            self.sim.step(dt / STEPS_PER_FRAME, base_cells, grown)
        self.embers.step(dt, self.sim.u, self.sim.v, base_cells, grown)
        self.power = float(flame_light(self.sim.heat)[..., 1].sum()) * POWER_SCALE

    def screen_fields(self) -> tuple:
        """Heat and smoke, stretched to the fire's size on screen."""
        heat = cv2.resize(self.sim.heat, self.size, interpolation=cv2.INTER_CUBIC)
        smoke = cv2.resize(self.sim.smoke, self.size, interpolation=cv2.INTER_CUBIC)
        return np.maximum(heat, 0.0), np.maximum(smoke, 0.0) * self.edge_fade

    def spark_points(self) -> tuple:
        """Screen x, y and brightness of each spark."""
        xs = self.left + self.embers.x * self.cell
        ys = self.top + self.embers.y * self.cell
        return xs, ys, self.embers.glow()


def soft_edges(size: tuple) -> np.ndarray:
    """1 in the middle, fading to 0 at the sides and top, so no hard box edge shows."""
    width, height = size
    across = np.clip(np.minimum(np.arange(width), np.arange(width)[::-1]) / (0.18 * width), 0.0, 1.0)
    down = np.clip(np.arange(height) / (0.08 * height), 0.0, 1.0)
    return (down[:, None] * across[None, :]).astype(np.float32)


def paste(target: np.ndarray, patch: np.ndarray, left: int, top: int, mode: str = "add") -> None:
    """Add (or take the bigger of) a patch into target, cutting off what falls outside."""
    height, width = target.shape[:2]
    x0, y0 = max(left, 0), max(top, 0)
    x1, y1 = min(left + patch.shape[1], width), min(top + patch.shape[0], height)
    if x0 >= x1 or y0 >= y1:
        return
    piece = patch[y0 - top:y1 - top, x0 - left:x1 - left]
    if mode == "max":
        np.maximum(target[y0:y1, x0:x1], piece, out=target[y0:y1, x0:x1])
    else:
        target[y0:y1, x0:x1] += piece
