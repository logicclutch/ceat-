"""Add simulated fires to a real warehouse clip, so it looks like CCTV of a fire.

Background: videos/demo/osha_warehouse_aisle.mp4 (a still camera for its
first 22 seconds). The fires are a fluid simulation (see fluid.py), coloured
by blackbody light, and they light up the room, bend the air above them and
fill the roof with smoke.

Run from the Ceat folder:
    training/.venv/bin/python videos/tools/firesim/make_fire_video.py \
        videos/demo/osha_warehouse_aisle.mp4 videos/demo/fire_warehouse_sim.mp4
Add --seconds 3 for a quick try.
"""

import argparse
import subprocess
from datetime import datetime, timedelta

import cv2
import numpy as np

import look
from fire import Fire, Spot, paste

WIDTH, HEIGHT = 1280, 960
SECONDS = 22.0                 # the camera pans after this
LIGHT_GAIN = 1.4               # how strongly the fires light up the room
SMOKE_THICKNESS = 1.3
REFLECTION = 0.16              # the shiny concrete floor mirrors a little flame
ROOF_SMOKE_STARTS, ROOF_SMOKE_FILLS = 5.0, 25.0   # seconds
ROOF_SMOKE_DEPTH = 0.42        # share of the picture height when full
CLOCK_START = datetime(2026, 12, 28, 15, 22, 7)

# Where the fires burn, in output pixels. All are on open floor in front of
# the forklift and the worker, so nothing in the clip should hide them.
SPOTS = [
    Spot(x=1040, y=885, base=130, lights_at=0.8, grows_for=7.0, seed=11),
    Spot(x=1188, y=258, base=40, lights_at=4.0, grows_for=6.0, seed=23),
    Spot(x=500, y=895, base=80, lights_at=8.5, grows_for=6.0, seed=37),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("background")
    parser.add_argument("output")
    parser.add_argument("--seconds", type=float, default=SECONDS)
    args = parser.parse_args()

    video = cv2.VideoCapture(args.background)
    fps = video.get(cv2.CAP_PROP_FPS)
    fires = [Fire(spot, (HEIGHT, WIDTH)) for spot in SPOTS]
    roof = look.RoofSmoke((HEIGHT, WIDTH), seed=5)
    grain = Grain((HEIGHT, WIDTH), np.random.default_rng(1))
    writer = open_writer(args.output, fps)

    for index in range(int(args.seconds * fps)):
        ok, frame = video.read()
        if not ok:
            break
        time = index / fps
        frame = cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_LANCZOS4)
        picture = burn(look.to_linear(frame), fires, roof, time, 1.0 / fps)
        out = look.to_screen(picture)
        out = grain.add(out)
        stamp(out, CLOCK_START + timedelta(seconds=time))
        writer.stdin.write(out.tobytes())
        if index % 60 == 0:
            print(f"{time:5.1f} s", flush=True)

    writer.stdin.close()
    writer.wait()


def burn(scene: np.ndarray, fires: list, roof: look.RoofSmoke, time: float, dt: float) -> np.ndarray:
    """One frame: the room lit by the fires, then heat haze, smoke and flames on top."""
    heat = np.zeros((HEIGHT, WIDTH), np.float32)
    smoke = np.zeros((HEIGHT, WIDTH), np.float32)
    flames = np.zeros((HEIGHT, WIDTH, 3), np.float32)
    room_light = np.zeros((HEIGHT, WIDTH), np.float32)

    for fire in fires:
        fire.update(time, dt)
        if fire.growth(time) == 0:
            continue
        fire_heat, fire_smoke = fire.screen_fields()
        paste(heat, fire_heat, fire.left, fire.top, mode="max")
        paste(smoke, fire_smoke, fire.left, fire.top)
        glow = look.flame_light(fire_heat)
        paste(flames, glow, fire.left, fire.top)
        paste(flames, floor_mirror(glow), fire.left, fire.top + fire.size[1])
        draw_sparks(flames, fire)
        room_light += fire.power * fire.spread

    if not room_light.any():
        return scene
    scene = cv2.multiply(scene, 1.0 + LIGHT_GAIN * room_light[..., None] * look.FIRE_LIGHT_COLOUR)
    scene = look.heat_haze(scene, heat, time)

    flames = cv2.GaussianBlur(flames, (0, 0), 1.1)  # the old camera is soft; match it
    lit_by = look.wide_blur(flames, 12)
    cover_with_smoke(scene, 1.0 - np.exp(-SMOKE_THICKNESS * smoke), look.smoke_colour(lit_by))

    filled = np.clip((time - ROOF_SMOKE_STARTS) / (ROOF_SMOKE_FILLS - ROOF_SMOKE_STARTS), 0.0, 1.0)
    if filled > 0:
        roof_cover = roof.alpha(ROOF_SMOKE_DEPTH * HEIGHT * filled, time)
        cover_with_smoke(scene, roof_cover, look.smoke_colour(0.3 * lit_by))

    scene += flames
    scene += look.bloom(flames)
    return scene


def cover_with_smoke(scene: np.ndarray, cover: np.ndarray, colour: np.ndarray) -> None:
    """Mix smoke over the scene in place: scene + cover * (colour - scene)."""
    colour -= scene
    colour *= cover[..., None]
    scene += colour


def floor_mirror(glow: np.ndarray) -> np.ndarray:
    """A dim, blurred, squashed upside-down copy of the flame, for the floor under it."""
    height = max(glow.shape[0] // 6, 1)
    mirrored = cv2.resize(glow[::-1][: glow.shape[0] // 2], (glow.shape[1], height))
    return REFLECTION * cv2.GaussianBlur(mirrored, (0, 0), 3)


def draw_sparks(flames: np.ndarray, fire: Fire) -> None:
    colour = look.flame_light(np.array([1.6], np.float32))[0]
    for x, y, glow in zip(*fire.spark_points()):
        cv2.circle(flames, (int(x), int(y)), 1, (colour * glow * 2.0).tolist(), -1, cv2.LINE_AA)


class Grain:
    """Camera sensor noise. A few noise frames are made once, then picked at random."""

    def __init__(self, shape: tuple, rng: np.random.Generator, count: int = 12):
        noise = rng.normal(0, 2.0, (count, *shape)).round()
        self.frames = np.repeat(noise[..., None], 3, axis=3).astype(np.int16)
        self.rng = rng

    def add(self, frame: np.ndarray) -> np.ndarray:
        noise = self.frames[self.rng.integers(len(self.frames))]
        return cv2.add(frame.astype(np.int16), noise).clip(0, 255).astype(np.uint8)


def stamp(frame: np.ndarray, moment: datetime) -> None:
    """Burn in a CCTV-style date, time and camera name."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    for text, place in ((moment.strftime("%d-%m-%Y  %H:%M:%S"), (24, 46)), ("CAM 04  WAREHOUSE B", (WIDTH - 360, HEIGHT - 28))):
        cv2.putText(frame, text, place, font, 0.9, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, text, place, font, 0.9, (235, 235, 235), 2, cv2.LINE_AA)


def open_writer(path: str, fps: float) -> subprocess.Popen:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
               "-s", f"{WIDTH}x{HEIGHT}", "-r", f"{fps:.5f}", "-i", "-",
               "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", path]
    return subprocess.Popen(command, stdin=subprocess.PIPE)


if __name__ == "__main__":
    main()
