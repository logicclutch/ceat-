"""Film the simulated hall with its 3 cameras: one MP4 video per camera.

Run from the Ceat folder:
    training/.venv/bin/python videos/tools/sim3d/render.py videos/demo/sim3d

It also writes tracks.json for the 3D tracking page: where every person and
the forklift is, 5 times a second, and the alerts. For this demo those
positions come from the simulation itself (see tracks.py).
"""

import argparse
import json
import math
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))

from paint import draw_faces, draw_thing  # noqa: E402
from rig import Camera  # noqa: E402
from scene import CAMERAS, draw_floor, floor_texture, rack_bays, walls  # noqa: E402
from shapes import forklift, worker  # noqa: E402
from story import ACTORS, LENGTH_SECONDS, heading, where  # noqa: E402
from tracks import tracks  # noqa: E402

FRAMES_PER_SECOND = 15
WALL_COLOUR = (62, 60, 58)  # the picture above the walls, if any shows
STRIDE_METRES = 1.4  # one full swing of the legs per 1.4 m walked
SHADOW_DARKNESS = 0.45


def file_name(camera: Camera) -> str:
    return camera.name.lower().replace(" ", "_") + ".mp4"


def shadow(picture: np.ndarray, camera: Camera, spot, radius: tuple[float, float], turn: float) -> None:
    """A soft dark patch on the floor under someone, from the lights above."""
    angles = np.linspace(0, 2 * math.pi, 20, endpoint=False)
    cos, sin = math.cos(turn), math.sin(turn)
    ring = np.column_stack([
        spot[0] + radius[0] * np.cos(angles) * cos - radius[1] * np.sin(angles) * sin,
        spot[1] + radius[0] * np.cos(angles) * sin + radius[1] * np.sin(angles) * cos,
        np.full(len(angles), 0.01),
    ])
    pixels, depth = camera.project(ring)
    if (depth < 0.5).any():
        return
    size = max(3, int(camera.focal * radius[1] / depth.mean()) | 1)
    # Only blur the small box around the shadow, not the whole picture.
    height, width = picture.shape[:2]
    left, top = np.floor(pixels.min(axis=0)).astype(int) - size
    right, bottom = np.ceil(pixels.max(axis=0)).astype(int) + size
    left, top = max(left, 0), max(top, 0)
    right, bottom = min(right, width), min(bottom, height)
    if right <= left or bottom <= top:
        return
    mask = np.zeros((bottom - top, right - left), np.float32)
    corners = np.round(pixels - (left, top)).astype(np.int32)
    cv2.fillPoly(mask, [corners], 1.0, cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (size, size), 0)
    patch = picture[top:bottom, left:right]
    patch[:] = (patch * (1 - SHADOW_DARKNESS * mask[..., None])).astype(np.uint8)


def actor_things(second: float, headings: dict[str, float], walked: dict[str, float]) -> list:
    """Each actor at this second: (floor spot, faces, balls, shadow size, heading).

    `headings` and `walked` carry on from the frame before, so pass the same dicts each time.
    """
    things = []
    for actor in ACTORS:
        spot = where(actor.route, second)
        turn = heading(actor.route, second, headings.get(actor.name, 0.0))
        headings[actor.name] = turn
        if actor.kind == "forklift":
            faces, balls = forklift(spot, turn)
            things.append((spot, faces, balls, (1.5, 0.75), turn))
        else:
            step = math.dist(where(actor.route, second - 1 / FRAMES_PER_SECOND), spot)
            walked[actor.name] = walked.get(actor.name, 0.0) + step
            swing = 2 * math.pi * walked[actor.name] / STRIDE_METRES
            moving = step > 0.01
            faces, balls = worker(spot, turn, swing, actor.look, walking=moving)
            things.append((spot, faces, balls, (0.32, 0.25), turn))
    return things


def film(camera: Camera, folder: Path) -> str:
    """Render one camera's whole video. Runs in its own process."""
    texture = floor_texture()
    bays = rack_bays()
    hall_walls = walls()
    path = folder / file_name(camera)
    # Write under a temporary name and rename at the end, so the web page never
    # plays a half-made video: the real name only appears when it is finished.
    unfinished = path.with_suffix(".part.mp4")
    ffmpeg = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{camera.width}x{camera.height}", "-r", str(FRAMES_PER_SECOND), "-i", "-",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(unfinished)],
        stdin=subprocess.PIPE,
    )
    rng = np.random.default_rng(len(camera.name))
    eye = np.asarray(camera.position[:2])
    headings: dict[str, float] = {}
    distances: dict[str, float] = {}
    background = np.full((camera.height, camera.width, 3), WALL_COLOUR, np.uint8)
    draw_floor(background, camera, texture)
    draw_faces(background, camera, hall_walls)

    for index in range(int(LENGTH_SECONDS * FRAMES_PER_SECOND)):
        second = index / FRAMES_PER_SECOND
        picture = background.copy()
        actors = actor_things(second, headings, distances)
        for spot, _, _, size, turn in actors:
            shadow(picture, camera, spot, size, turn)
        things = [(centre, faces, []) for centre, faces in bays]
        things += [(spot, faces, balls) for spot, faces, balls, _, _ in actors]
        things.sort(key=lambda thing: -math.dist(thing[0], eye))
        for _, faces, balls in things:
            draw_thing(picture, camera, faces, balls)
        # A real camera: a little blur and sensor noise.
        picture = cv2.GaussianBlur(picture, (0, 0), 0.6)
        noise = rng.normal(0, 2.5, picture.shape)
        picture = np.clip(picture + noise, 0, 255).astype(np.uint8)
        ffmpeg.stdin.write(picture.tobytes())
    ffmpeg.stdin.close()
    if ffmpeg.wait() != 0:
        raise RuntimeError(f"ffmpeg could not write {path}")
    unfinished.replace(path)
    return str(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="where to write the videos")
    parser.add_argument("--tracks-only", action="store_true", help="skip the videos, only write tracks.json")
    args = parser.parse_args()
    folder = Path(args.folder)
    folder.mkdir(parents=True, exist_ok=True)
    if not args.tracks_only:
        with Pool(len(CAMERAS)) as pool:
            for path in pool.starmap(film, [(camera, folder) for camera in CAMERAS]):
                print("wrote", path)
    videos = {camera.name: file_name(camera) for camera in CAMERAS}
    (folder / "tracks.json").write_text(json.dumps(tracks(videos)))
    print("wrote", folder / "tracks.json")


if __name__ == "__main__":
    main()
