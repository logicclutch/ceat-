"""Draw solid things into a camera's picture, far ones first so near ones cover them."""

import cv2
import numpy as np

from rig import Camera
from shapes import Ball, Face

LIGHT = np.array([0.35, 0.25, 1.0]) / np.linalg.norm([0.35, 0.25, 1.0])
AMBIENT = 0.5
NEAR = 0.15  # metres in front of the lens. Closer parts are cut off.
SHIFT = 4  # OpenCV draws with 1/16 pixel steps, for smooth edges
HAZE = np.array([150, 150, 145])  # far things fade to this
HAZE_METRES = 90.0


def face_normal(corners: np.ndarray) -> np.ndarray:
    """Newell's method: works for any flat polygon, whichever way its corners go round."""
    nxt = np.roll(corners, -1, axis=0)
    normal = np.array([
        np.sum((corners[:, 1] - nxt[:, 1]) * (corners[:, 2] + nxt[:, 2])),
        np.sum((corners[:, 2] - nxt[:, 2]) * (corners[:, 0] + nxt[:, 0])),
        np.sum((corners[:, 0] - nxt[:, 0]) * (corners[:, 1] + nxt[:, 1])),
    ])
    length = np.linalg.norm(normal)
    return normal / length if length else normal


def clip_near(local: np.ndarray) -> np.ndarray:
    """Cut a polygon in camera space to the part in front of the near plane."""
    kept = []
    for i, point in enumerate(local):
        before = local[i - 1]
        point_in, before_in = point[2] >= NEAR, before[2] >= NEAR
        if point_in != before_in:
            part = (NEAR - before[2]) / (point[2] - before[2])
            kept.append(before + part * (point - before))
        if point_in:
            kept.append(point)
    return np.array(kept)


def shade(colour, normal: np.ndarray, depth: float) -> tuple[int, ...]:
    light = AMBIENT + (1 - AMBIENT) * max(0.0, float(normal @ LIGHT))
    lit = np.asarray(colour, float) * light
    fade = min(0.4, depth / HAZE_METRES)
    return tuple(int(v) for v in lit * (1 - fade) + HAZE * fade)


def draw_faces(picture: np.ndarray, camera: Camera, faces: list[Face]) -> None:
    eye = np.asarray(camera.position, float)
    ready = []
    for corners, colour in faces:
        normal = face_normal(corners)
        middle = corners.mean(axis=0)
        if normal @ (eye - middle) <= 0:
            continue  # facing away
        local = clip_near(camera.to_camera(corners))
        if len(local) < 3:
            continue
        ready.append((local[:, 2].mean(), local, normal, colour))
    ready.sort(key=lambda item: -item[0])
    for depth, local, normal, colour in ready:
        pixels = np.column_stack([
            camera.focal * local[:, 0] / local[:, 2] + camera.width / 2,
            camera.focal * local[:, 1] / local[:, 2] + camera.height / 2,
        ])
        points = np.round(pixels * (1 << SHIFT)).astype(np.int32)
        cv2.fillPoly(picture, [points], shade(colour, normal, depth), cv2.LINE_AA, SHIFT)


def draw_ball(picture: np.ndarray, camera: Camera, ball: Ball) -> None:
    pixels, depth = camera.project(ball.centre[None])
    if depth[0] < NEAR:
        return
    radius = camera.focal * ball.radius / depth[0]
    cx, cy = pixels[0]
    skin = shade(ball.colour, np.array([0.2, -0.3, 0.6]) / 0.7, depth[0])
    point = (int(cx * 16), int(cy * 16))
    cv2.circle(picture, point, int(radius * 16), skin, -1, cv2.LINE_AA, SHIFT)
    if ball.hat is None:
        return
    hat = shade(ball.hat, np.array([0, 0, 1.0]), depth[0])
    top = (int(cx * 16), int((cy - 0.18 * radius) * 16))
    axes = (int(1.08 * radius * 16), int(0.98 * radius * 16))
    cv2.ellipse(picture, top, axes, 0, 180, 360, hat, -1, cv2.LINE_AA, SHIFT)
    brim = (int(cx * 16), int((cy - 0.16 * radius) * 16))
    cv2.ellipse(picture, brim, (int(1.3 * radius * 16), int(0.22 * radius * 16)), 0, 0, 360, hat, -1, cv2.LINE_AA, SHIFT)


def draw_thing(picture: np.ndarray, camera: Camera, faces: list[Face], balls: list[Ball]) -> None:
    """One thing: its faces, then its balls (heads) on top, as heads are always outermost."""
    draw_faces(picture, camera, faces)
    for ball in balls:
        draw_ball(picture, camera, ball)
