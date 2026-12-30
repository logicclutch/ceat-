"""The 3D tracking data for the demo page, worked out from the story.

This is the "fake" part of the demo: positions come straight from the
simulation, not from the detectors, so every person is tracked smoothly.
The page says so. Everything else (layout, cameras, alerts) is real maths.
"""

import math

import numpy as np
from rig import Camera
from scene import CAMERAS, CHARGING_BAY, HALL, RACK_HEIGHT, RACK_RUNS, WALKWAY
from story import ACTORS, LENGTH_SECONDS, where

STEPS_PER_SECOND = 5
NEAR_MISS_METRES = 1.4  # a person this close to the forklift is a near-miss (Asha passes at 1.5 m, on her own side of the line)
ALERT_GAP_SECONDS = 5.0  # the same alert again within 5 s is the same alert


def inside(point: tuple[float, float], polygon: list[tuple[float, float]]) -> bool:
    """True if the floor point is inside the polygon (ray casting)."""
    x, y = point
    result = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            result = not result
    return result


def seen_by(camera: Camera, spot: tuple[float, float]) -> bool:
    """True if a person standing on this spot is in the camera's picture."""
    middle = np.array([[spot[0], spot[1], 0.9]])
    pixels, depth = camera.project(middle)
    x, y = pixels[0]
    return depth[0] > 0.5 and 0 <= x < camera.width and 0 <= y < camera.height


def steps() -> list[dict]:
    """Where every actor is, 5 times a second, and which cameras see it."""
    result = []
    for index in range(int(LENGTH_SECONDS * STEPS_PER_SECOND)):
        second = index / STEPS_PER_SECOND
        actors = []
        for actor in ACTORS:
            spot = where(actor.route, second)
            actors.append({
                "name": actor.name,
                "kind": actor.kind,
                "spot": [round(spot[0], 2), round(spot[1], 2)],
                "cameras": [camera.name for camera in CAMERAS if seen_by(camera, spot)],
            })
        result.append({"second": round(second, 2), "actors": actors})
    return result


def problems(step: dict) -> list[tuple[str, str, str]]:
    """(kind, who, message) for everything wrong at this step."""
    found = []
    forklifts = [a for a in step["actors"] if a["kind"] == "forklift"]
    for person in (a for a in step["actors"] if a["kind"] == "person"):
        if inside(tuple(person["spot"]), CHARGING_BAY):
            found.append(("zone", person["name"], f"{person['name']} walked into the battery charging bay"))
        for forklift in forklifts:
            gap = math.dist(person["spot"], forklift["spot"])
            if gap < NEAR_MISS_METRES:
                found.append(("forklift", person["name"],
                              f"{forklift['name']} came {gap:.1f} m from {person['name']}"))
    return found


def alerts(all_steps: list[dict]) -> list[dict]:
    """One alert per incident: the first step it shows, not every step after."""
    last_seen: dict[tuple[str, str], float] = {}
    result = []
    for step in all_steps:
        for kind, who, message in problems(step):
            key = (kind, who)
            if step["second"] - last_seen.get(key, -math.inf) > ALERT_GAP_SECONDS:
                person = next(a for a in step["actors"] if a["name"] == who)
                result.append({
                    "second": step["second"], "kind": kind, "who": who, "message": message,
                    "spot": person["spot"], "cameras": person["cameras"],
                })
            last_seen[key] = step["second"]
    return result


def layout() -> dict:
    """The hall for the 3D view: walls, racks, the bay, the walkway and cameras."""
    return {
        "hall": list(HALL),
        "rack_height": RACK_HEIGHT,
        "racks": [{"x": [start, end], "y": [face, face + depth]} for start, end, face, depth in RACK_RUNS],
        "charging_bay": [list(p) for p in CHARGING_BAY],
        "walkway": list(WALKWAY),
        "cameras": [{"name": c.name, "position": list(c.position), "look_at": list(c.look_at)}
                    for c in CAMERAS],
    }


def tracks(video_files: dict[str, str]) -> dict:
    """Everything the 3D page needs, in one JSON-ready dict."""
    all_steps = steps()
    return {
        "simulated": True,
        "length_seconds": LENGTH_SECONDS,
        "steps_per_second": STEPS_PER_SECOND,
        "near_miss_metres": NEAR_MISS_METRES,
        "layout": layout(),
        "videos": video_files,
        "steps": all_steps,
        "alerts": alerts(all_steps),
    }
