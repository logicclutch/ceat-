"""How the fire looks on camera: flame colour, fire light, smoke and the lens.

All mixing is done in "linear" light (real light amounts), then turned back
into normal screen values at the end, like a camera does.
Colours are in OpenCV order: blue, green, red.
"""

import cv2
import numpy as np

# Flame colour comes from glowing soot, which follows Planck's law for a hot body.
WAVELENGTHS = np.array([465e-9, 550e-9, 610e-9])  # blue, green and red light, metres
PLANCK_C2 = 1.4388e-2                             # metre kelvin
KELVIN_COLD, KELVIN_PER_HEAT, KELVIN_MAX = 800.0, 800.0, 2100.0
FLAME_EXPOSURE = 1.8        # camera exposure for the flames
LUT_SIZE, LUT_TOP_HEAT = 1024, 2.0

GAMMA = 2.2
FIRE_LIGHT_COLOUR = np.array([0.25, 0.55, 1.0], np.float32)


def planck(kelvin: np.ndarray) -> np.ndarray:
    """Light given off by a hot body at each colour, for each temperature."""
    lam = WAVELENGTHS[None, :]
    return 1.0 / (lam**5 * (np.exp(PLANCK_C2 / (lam * kelvin[:, None])) - 1.0))


def flame_table() -> np.ndarray:
    """Linear BGR light for LUT_SIZE heat steps from 0 to LUT_TOP_HEAT."""
    heat = np.linspace(0.0, LUT_TOP_HEAT, LUT_SIZE)
    kelvin = np.minimum(KELVIN_COLD + KELVIN_PER_HEAT * heat, KELVIN_MAX)
    light = planck(kelvin) / planck(np.array([1800.0]))[0, 1]
    # Thin, cool gas lets most light through: it glows less than a thick flame.
    thickness = 1.0 - np.exp(-6.0 * heat)
    return (FLAME_EXPOSURE * light * thickness[:, None]).astype(np.float32)


FLAME_TABLE = flame_table()


def flame_light(heat: np.ndarray) -> np.ndarray:
    """Linear BGR light given off by gas at this heat."""
    index = np.clip(heat * ((LUT_SIZE - 1) / LUT_TOP_HEAT), 0, LUT_SIZE - 1).astype(np.int32)
    return FLAME_TABLE[index]


LINEAR_TABLE = ((np.arange(256) / 255.0) ** GAMMA).astype(np.float32)
SCREEN_TABLE_SIZE = 16384
SCREEN_TABLE_TOP = 8.0         # brightest light the table covers; brighter is white anyway


def to_linear(frame: np.ndarray) -> np.ndarray:
    return LINEAR_TABLE[frame]


def _screen_curve(light: np.ndarray) -> np.ndarray:
    """Linear light back to 8-bit, with a soft roll-off where the sensor fills up."""
    knee = 0.8
    over = np.maximum(light - knee, 0.0)
    light = np.minimum(light, knee) + (1.0 - knee) * (1.0 - np.exp(-over / (1.0 - knee)))
    return (np.clip(light, 0.0, 1.0) ** (1.0 / GAMMA) * 255.0 + 0.5).astype(np.uint8)


# The table is indexed by the square root of the light, so dark tones (where
# the eye sees small steps) get many more entries than bright ones.
SCREEN_TABLE = _screen_curve(np.linspace(0.0, 1.0, SCREEN_TABLE_SIZE) ** 2 * SCREEN_TABLE_TOP)


def to_screen(light: np.ndarray) -> np.ndarray:
    light = np.clip(light, 0.0, SCREEN_TABLE_TOP)
    light *= 1.0 / SCREEN_TABLE_TOP
    np.sqrt(light, out=light)
    light *= SCREEN_TABLE_SIZE - 1
    return SCREEN_TABLE[light.astype(np.int32)]


def wide_blur(image: np.ndarray, sigma: float, shrink: int = 4) -> np.ndarray:
    """A big blur done on a smaller copy, then scaled back. Looks the same, far faster."""
    height, width = image.shape[:2]
    small = cv2.resize(image, (width // shrink, height // shrink), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / shrink)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_LINEAR)


def light_spread(shape: tuple, x: float, y: float, reach: float) -> np.ndarray:
    """How much of a fire's light lands on each pixel.

    Falls off with distance squared. The floor goes away from the camera, so
    a step up the screen is a longer step on the floor than a step sideways.
    """
    height, width = shape
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    dy = np.where(ys < y, (y - ys) * 1.8, (ys - y) * 1.2)
    distance2 = ((xs - x) ** 2 + dy**2) / reach**2
    return (1.0 / (1.0 + distance2)).astype(np.float32)


def smoke_colour(lit_by: np.ndarray) -> np.ndarray:
    """Dark grey smoke, warmed by the flames under it."""
    return np.float32(0.05) + 0.25 * lit_by


def bloom(light: np.ndarray) -> np.ndarray:
    """The soft glow a camera lens puts around very bright light."""
    near = wide_blur(light, 4, shrink=2)
    far = wide_blur(light, 32, shrink=8)
    return 0.25 * near + 0.35 * far


class RoofSmoke:
    """Hot smoke rises, hits the roof and spreads into a layer that slowly thickens."""

    def __init__(self, shape: tuple, seed: int):
        height, width = shape
        rng = np.random.default_rng(seed)
        texture = np.zeros((height, width * 2), np.float32)
        for size, weight in ((6, 0.5), (14, 0.3), (40, 0.2)):
            coarse = rng.random((max(height // size, 2), max(width * 2 // size, 2))).astype(np.float32)
            texture += weight * cv2.resize(coarse, (width * 2, height), interpolation=cv2.INTER_CUBIC)
        self.texture = cv2.GaussianBlur(texture, (0, 0), 3)
        self.rows = np.arange(height, dtype=np.float32)[:, None]
        self.width = width

    def alpha(self, depth: float, time: float) -> np.ndarray:
        """How much the roof smoke hides, for a layer `depth` pixels thick."""
        shift = int(time * 9) % self.width
        texture = self.texture[:, shift:shift + self.width]
        if depth < 1:
            return np.zeros_like(texture)
        fade = np.clip(1.0 - self.rows / depth, 0.0, 1.0) ** 1.4
        return np.clip(0.8 * fade * (0.55 + 0.9 * (texture - 0.5)), 0.0, 0.85)


def heat_haze(image: np.ndarray, heat: np.ndarray, time: float) -> np.ndarray:
    """Bend the picture where hot air rises, like over a road in summer."""
    height, width = heat.shape
    strength = cv2.GaussianBlur(heat, (0, 0), 6)
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    wave_x = np.sin(ys * 0.21 + time * 11.0) + 0.5 * np.sin(ys * 0.53 - time * 17.0)
    wave_y = np.sin(xs * 0.17 + time * 9.0)
    return cv2.remap(image, xs + 2.2 * strength * wave_x, ys + 1.6 * strength * wave_y,
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
