"""A pinhole camera for the simulation: where it is, where it looks, and how it sees.

World axes, in metres: x along the hall, y across it, z up. The floor is z = 0.
Picture axes follow OpenCV: x to the right, y down, from the top-left corner.
"""

from dataclasses import dataclass
from functools import cached_property

import numpy as np


@dataclass(frozen=True)
class Camera:
    name: str
    position: tuple[float, float, float]
    look_at: tuple[float, float, float]
    width: int = 1280
    height: int = 720
    fov_degrees: float = 72.0  # across the picture

    # cached_property: worked out once per camera, not on every one of the
    # thousands of calls a frame makes. The camera never moves.
    @cached_property
    def focal(self) -> float:
        return (self.width / 2) / np.tan(np.radians(self.fov_degrees) / 2)

    @cached_property
    def matrix(self) -> np.ndarray:
        """K: camera space to pixels."""
        return np.array([
            [self.focal, 0, self.width / 2],
            [0, self.focal, self.height / 2],
            [0, 0, 1],
        ])

    @cached_property
    def rotation(self) -> np.ndarray:
        """R: world to camera space. Rows: right, down, forward."""
        forward = np.subtract(self.look_at, self.position).astype(float)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, [0, 0, 1])
        right /= np.linalg.norm(right)
        down = np.cross(forward, right)
        return np.array([right, down, forward])

    def to_camera(self, points: np.ndarray) -> np.ndarray:
        """World points (N x 3) in camera space. Column 2 is the depth."""
        return (np.asarray(points, float) - self.position) @ self.rotation.T

    def project(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Pixels (N x 2) and depths (N) of world points (N x 3)."""
        local = self.to_camera(points)
        depth = local[:, 2]
        safe = np.maximum(depth, 1e-3)
        pixels = np.column_stack([
            self.focal * local[:, 0] / safe + self.width / 2,
            self.focal * local[:, 1] / safe + self.height / 2,
        ])
        return pixels, depth

    def floor_to_picture(self) -> np.ndarray:
        """The 3 x 3 homography from floor metres (x, y) to pixels. Exact, no lens bending."""
        rotation = self.rotation
        shift = -rotation @ np.asarray(self.position, float)
        return self.matrix @ np.column_stack([rotation[:, 0], rotation[:, 1], shift])
