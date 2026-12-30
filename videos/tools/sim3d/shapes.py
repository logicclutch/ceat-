"""The solid things in the simulation, as flat faces: boxes, round limbs, workers, a forklift.

A face is (corners, colour): corners are world points (N x 3) going round the
outside, colour is BGR. A ball is drawn as a circle, so it has its own type.
"""

import math
from dataclasses import dataclass

import numpy as np

Face = tuple[np.ndarray, tuple[int, int, int]]
LIMB_SIDES = 10


@dataclass(frozen=True)
class Ball:
    centre: np.ndarray
    radius: float
    colour: tuple[int, int, int]
    hat: tuple[int, int, int] | None = None  # a hard hat on top, for heads


def box(centre, size, colour, turn: float = 0.0) -> list[Face]:
    """A box standing on its own bottom. `centre` is the middle of the bottom face."""
    cx, cy, cz = centre
    lx, ly, lz = size[0] / 2, size[1] / 2, size[2]
    cos, sin = math.cos(turn), math.sin(turn)
    corners = []
    for z in (cz, cz + lz):
        for dx, dy in ((-lx, -ly), (lx, -ly), (lx, ly), (-lx, ly)):
            corners.append((cx + dx * cos - dy * sin, cy + dx * sin + dy * cos, z))
    c = np.array(corners)
    sides = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    faces = [(c[list(side)], colour) for side in sides]
    faces.append((c[[4, 5, 6, 7]], colour))  # top
    faces.append((c[[3, 2, 1, 0]], colour))  # bottom
    return faces


def limb(start, end, start_radius, end_radius, colour, flat: float = 1.0) -> list[Face]:
    """A rounded limb from `start` to `end`. `flat` below 1 squashes it front to back."""
    start, end = np.asarray(start, float), np.asarray(end, float)
    axis = end - start
    axis /= np.linalg.norm(axis)
    helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
    side = np.cross(axis, helper)
    side /= np.linalg.norm(side)
    front = np.cross(axis, side)
    rings = []
    for centre, radius in ((start, start_radius), (end, end_radius)):
        ring = [
            centre + radius * (math.cos(a) * side + flat * math.sin(a) * front)
            for a in np.linspace(0, 2 * math.pi, LIMB_SIDES, endpoint=False)
        ]
        rings.append(np.array(ring))
    faces = []
    for i in range(LIMB_SIDES):
        j = (i + 1) % LIMB_SIDES
        faces.append((np.array([rings[0][i], rings[0][j], rings[1][j], rings[1][i]]), colour))
    faces.append((rings[1], colour))
    faces.append((rings[0][::-1], colour))
    return faces


@dataclass(frozen=True)
class Look:
    """How a worker is dressed."""

    vest: tuple[int, int, int]
    trousers: tuple[int, int, int]
    sleeves: tuple[int, int, int]
    skin: tuple[int, int, int]
    hat: tuple[int, int, int]
    height: float = 1.75


def worker(feet, heading: float, stride_phase: float, look: Look, walking: bool = True):
    """A worker standing at `feet` (x, y), facing `heading` (radians), mid-stride at `stride_phase`."""
    scale = look.height / 1.75
    x, y = feet
    ahead = np.array([math.cos(heading), math.sin(heading), 0.0])
    right = np.array([math.sin(heading), -math.cos(heading), 0.0])
    up = np.array([0, 0, 1.0])
    base = np.array([x, y, 0.0])
    swing = math.sin(stride_phase) * (0.42 if walking else 0.0)  # radians
    bob = abs(math.cos(stride_phase)) * 0.025 * walking

    def at(forward, sideways, height):
        return base + forward * ahead + sideways * right + (height * scale + bob) * up

    faces = []
    hip_z, shoulder_z = 0.92, 1.43
    for sign, phase in ((1, swing), (-1, -swing)):
        hip = at(0, 0.1 * sign, hip_z)
        foot = hip + 0.88 * scale * (math.sin(phase) * ahead - math.cos(phase) * up)
        faces += limb(hip, foot, 0.085 * scale, 0.06 * scale, look.trousers)
        toe = foot + 0.16 * ahead - 0.03 * up
        faces += limb(foot - 0.04 * ahead, toe, 0.055, 0.045, (35, 35, 40))
    faces += limb(at(0, 0, hip_z - 0.05), at(0, 0, shoulder_z), 0.2 * scale, 0.22 * scale, look.vest, flat=0.6)
    for sign, phase in ((1, -swing * 0.8), (-1, swing * 0.8)):
        shoulder = at(0, 0.25 * sign, shoulder_z - 0.04)
        hand = shoulder + 0.62 * scale * (math.sin(phase) * ahead - math.cos(phase) * up) + 0.03 * sign * right
        elbow = (shoulder + hand) / 2
        faces += limb(shoulder, elbow, 0.06 * scale, 0.05 * scale, look.sleeves)
        faces += limb(elbow, hand, 0.05 * scale, 0.042 * scale, look.sleeves)
        faces += limb(hand, hand - 0.07 * up, 0.045, 0.035, look.skin)
    faces += limb(at(0, 0, shoulder_z - 0.02), at(0, 0, 1.53), 0.06 * scale, 0.055 * scale, look.skin)
    head = Ball(at(0.01, 0, 1.63), 0.115 * scale, look.skin, look.hat)
    return faces, [head]


def forklift(spot, heading: float, fork_height: float = 0.15):
    """A counterbalance forklift. `spot` is the middle of its body on the floor."""
    x, y = spot
    ahead = np.array([math.cos(heading), math.sin(heading), 0.0])
    right = np.array([math.sin(heading), -math.cos(heading), 0.0])

    def place(forward, sideways):
        point = np.array([x, y, 0.0]) + forward * ahead + sideways * right
        return (point[0], point[1], 0.0)

    body, dark, steel = (20, 160, 235), (40, 40, 45), (90, 90, 95)
    faces = []
    faces += box(place(0, 0), (2.0, 1.15, 1.1), body, heading)  # body
    faces += box(place(-0.75, 0), (0.6, 1.1, 1.35), (15, 130, 200), heading)  # counterweight
    # Overhead guard: four posts and a roof
    for forward in (-0.45, 0.55):
        for sideways in (-0.5, 0.5):
            post = place(forward, sideways)
            faces += box((post[0], post[1], 1.1), (0.07, 0.07, 1.05), dark, heading)
    roof = place(0.05, 0)
    faces += box((roof[0], roof[1], 2.15), (1.1, 1.1, 0.06), dark, heading)
    # Mast and forks in front
    for sideways in (-0.35, 0.35):
        mast = place(1.08, sideways)
        faces += box(mast, (0.1, 0.12, 2.4), steel, heading)
        fork = place(1.65, sideways * 0.8)
        faces += box((fork[0], fork[1], fork_height), (1.1, 0.12, 0.05), steel, heading)
    # Wheels
    for forward in (-0.6, 0.6):
        for sideways in (-0.6, 0.6):
            wheel = place(forward, sideways)
            faces += box(wheel, (0.55, 0.22, 0.5), dark, heading)
    driver_look = Look((30, 200, 255), (60, 40, 30), (120, 80, 50), (120, 160, 210), (0, 215, 255))
    seat = place(0.0, 0.0)
    return faces, [Ball(np.array([seat[0], seat[1], 1.78]), 0.115, driver_look.skin, driver_look.hat)]
