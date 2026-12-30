"""A small 2D fire: fuel burns into heat and smoke, and moving air carries them.

This is "stable fluids" (Jos Stam, 1999): carry everything along the flow,
then fix the flow so air is not created or lost. Hot gas is pushed up
(buoyancy) and small swirls are kept alive (vorticity confinement). That
gives the licking, curling look of real flames.

The grid's rows go down the screen, so "up" is a negative v.
Speeds are in grid cells per second.
"""

import cv2
import numpy as np

FUEL_RATE = 40.0       # fuel added per second at the burning strip
BURN_RATE = 5.0        # share of the fuel that burns each second
SOOT_PER_FUEL = 0.25   # smoke made by one unit of burnt fuel
BUOYANCY = 55.0        # how hard heat pushes up
SMOKE_WEIGHT = 3.0     # how hard smoke pulls down
COOLING = 1.5          # how fast hot gas cools
SMOKE_FADE = 0.04      # how fast smoke thins out
SWIRL = 6.0            # vorticity confinement strength
GUSTS = 220.0          # strength of the random draughts
INJECT_SPEED = 10.0    # gas leaves the fuel at this speed
PRESSURE_STEPS = 30


class FireSim:
    """One fire, burning from a strip of fuel at the bottom of its grid."""

    def __init__(self, width: int, height: int, seed: int):
        self.width, self.height = width, height
        shape = (height, width)
        self.u = np.zeros(shape, np.float32)       # speed to the right
        self.v = np.zeros(shape, np.float32)       # speed down (up is negative)
        self.heat = np.zeros(shape, np.float32)
        self.smoke = np.zeros(shape, np.float32)
        self.fuel = np.zeros(shape, np.float32)
        self.pressure = np.zeros(shape, np.float32)
        self.rng = np.random.default_rng(seed)
        ys, xs = np.mgrid[0:height, 0:width]
        self.xs, self.ys = xs.astype(np.float32), ys.astype(np.float32)
        self.gusts = np.zeros((height // 10 + 2, width // 10 + 2), np.float32)
        self.flicker = np.zeros(width // 3 + 2, np.float32)
        # Draughts are weak at the floor and strong higher up the plume.
        self.gust_height = (1.0 - self.ys / height) ** 0.7

    def step(self, dt: float, base_cells: float, strength: float) -> None:
        """Move the fire on by dt seconds.

        base_cells is the width of the burning strip; strength (0 to 1)
        is how well it is burning.
        """
        self._feed(dt, base_cells, strength)
        self._burn(dt)
        self._push(dt)
        u, v = self.u, self.v
        self.u, self.v = self._carry(u, u, v, dt), self._carry(v, u, v, dt)
        self._keep_volume()
        self.heat = self._carry(self.heat, self.u, self.v, dt)
        self.smoke = self._carry(self.smoke, self.u, self.v, dt)
        self.fuel = self._carry(self.fuel, self.u, self.v, dt)
        self.heat *= np.float32(np.exp(-COOLING * dt))
        self.smoke *= np.float32(np.exp(-SMOKE_FADE * dt))

    def strip_profile(self, base_cells: float) -> np.ndarray:
        """How much each column of the bottom row is burning, 0 to 1."""
        middle = self.width / 2
        distance = np.abs(np.arange(self.width) - middle + 0.5) / max(base_cells / 2, 1.0)
        return np.clip(1.0 - distance**4, 0.0, 1.0).astype(np.float32)

    def _feed(self, dt: float, base_cells: float, strength: float) -> None:
        # Flicker: the fuel comes off in uneven, changing patches.
        self.flicker = 0.8 * self.flicker + 0.6 * self.rng.normal(size=self.flicker.shape)
        flicker = np.interp(np.arange(self.width), np.linspace(0, self.width - 1, self.flicker.size), self.flicker)
        profile = self.strip_profile(base_cells)
        amount = dt * FUEL_RATE * strength * profile * np.clip(1.0 + 0.7 * flicker, 0.0, None)
        self.fuel[-3:] += amount.astype(np.float32)
        self.v[-3:] = np.minimum(self.v[-3:], -INJECT_SPEED * strength * profile)

    def _burn(self, dt: float) -> None:
        burnt = self.fuel * np.float32(1.0 - np.exp(-BURN_RATE * dt))
        self.fuel -= burnt
        self.heat += burnt
        self.smoke += burnt * SOOT_PER_FUEL

    def _push(self, dt: float) -> None:
        self.v -= dt * (BUOYANCY * self.heat - SMOKE_WEIGHT * self.smoke)

        curl = np.gradient(self.v, axis=1) - np.gradient(self.u, axis=0)
        grad_y, grad_x = np.gradient(np.abs(curl))
        length = np.sqrt(grad_x**2 + grad_y**2) + 1e-5
        self.u += dt * SWIRL * (grad_y / length) * curl
        self.v -= dt * SWIRL * (grad_x / length) * curl

        # Slow random draughts, from a smooth changing "stream function".
        self.gusts = 0.93 * self.gusts + 0.37 * self.rng.normal(size=self.gusts.shape).astype(np.float32)
        stream = cv2.resize(self.gusts, (self.width, self.height), interpolation=cv2.INTER_CUBIC)
        push_y, push_x = np.gradient(stream)
        scale = dt * GUSTS * self.gust_height
        self.u += scale * push_y
        self.v -= scale * push_x

    def _carry(self, field: np.ndarray, u: np.ndarray, v: np.ndarray, dt: float) -> np.ndarray:
        """Move a field along the flow: each cell takes the value from upstream."""
        return cv2.remap(field, self.xs - dt * u, self.ys - dt * v, cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)

    def _keep_volume(self) -> None:
        """Remove the part of the flow that squeezes or stretches the air."""
        spread = np.gradient(self.u, axis=1) + np.gradient(self.v, axis=0)
        p = self.pressure
        for _ in range(PRESSURE_STEPS):
            padded = np.pad(p, 1)
            padded[-1, 1:-1] = p[-1]  # the floor is solid: no pressure drop through it
            p = (padded[1:-1, :-2] + padded[1:-1, 2:] + padded[:-2, 1:-1] + padded[2:, 1:-1] - spread) / 4
        self.pressure = p
        grad_y, grad_x = np.gradient(p)
        self.u -= grad_x
        self.v -= grad_y
        self.v[-1] = np.minimum(self.v[-1], 0.0)  # nothing flows down into the floor
