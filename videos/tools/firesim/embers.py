"""Glowing sparks thrown up by a fire.

Each spark rides the fire's air flow with some lag (drag), wobbles a little,
and cools down until it goes dark. Positions are in the fire's grid cells.
"""

import numpy as np

SPARKS_PER_SECOND = 7.0
DRAG = 3.0          # how quickly a spark catches up with the air around it
WOBBLE = 25.0       # random push, cells per second squared
GRAVITY = 6.0       # sparks are heavier than hot air


class Embers:
    def __init__(self, seed: int):
        self.rng = np.random.default_rng(seed)
        self.x = np.zeros(0, np.float32)
        self.y = np.zeros(0, np.float32)
        self.vx = np.zeros(0, np.float32)
        self.vy = np.zeros(0, np.float32)
        self.age = np.zeros(0, np.float32)
        self.life = np.zeros(0, np.float32)

    def step(self, dt: float, u: np.ndarray, v: np.ndarray, base_cells: float, strength: float) -> None:
        height, width = u.shape
        self._spawn(dt, width, height, base_cells, strength)
        if self.x.size == 0:
            return
        cols = np.clip(self.x.astype(int), 0, width - 1)
        rows = np.clip(self.y.astype(int), 0, height - 1)
        self.vx += dt * (DRAG * (u[rows, cols] - self.vx) + WOBBLE * self.rng.normal(size=self.x.size))
        self.vy += dt * (DRAG * (v[rows, cols] - self.vy) + WOBBLE * self.rng.normal(size=self.x.size) + GRAVITY)
        self.x += dt * self.vx
        self.y += dt * self.vy
        self.age += dt
        alive = (self.age < self.life) & (self.x >= 0) & (self.x < width) & (self.y >= 0) & (self.y < height)
        for name in ("x", "y", "vx", "vy", "age", "life"):
            setattr(self, name, getattr(self, name)[alive])

    def glow(self) -> np.ndarray:
        """How bright each spark is, 1 when new and 0 when dead."""
        return np.clip(1.0 - self.age / self.life, 0.0, 1.0) ** 1.5

    def _spawn(self, dt: float, width: int, height: int, base_cells: float, strength: float) -> None:
        count = self.rng.poisson(SPARKS_PER_SECOND * strength * dt)
        if count == 0:
            return
        x = width / 2 + self.rng.uniform(-0.4, 0.4, count) * base_cells
        y = height - 2 - self.rng.uniform(0, 4, count)
        self.x = np.append(self.x, x).astype(np.float32)
        self.y = np.append(self.y, y).astype(np.float32)
        self.vx = np.append(self.vx, self.rng.normal(0, 6, count)).astype(np.float32)
        self.vy = np.append(self.vy, -self.rng.uniform(15, 40, count)).astype(np.float32)
        self.age = np.append(self.age, np.zeros(count)).astype(np.float32)
        self.life = np.append(self.life, self.rng.uniform(0.6, 2.2, count)).astype(np.float32)
