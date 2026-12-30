"""Keep one thread running for each camera that a check watches.

Cameras are added, changed and removed on the Cameras page while the checks
run. Every few seconds the keeper looks at the camera list again:
  - a new camera is started,
  - a removed camera, or one with the check unticked, is stopped,
  - a camera with a new area or source is stopped and started again.
A video file plays once. It plays again only if its camera is changed.
"""

import logging
import threading
from collections.abc import Callable
from typing import NamedTuple

from safety.camera_list import CameraList

LOOK_AGAIN_SECONDS = 5

log = logging.getLogger(__name__)

Watch = Callable[[dict, threading.Event], None]


class Running(NamedTuple):
    camera: dict
    stop: threading.Event


def keep_watching(
    cameras: CameraList, check: str, watch: Watch, stop: threading.Event | None = None
) -> None:
    """Run watch(camera, stop) in its own thread for every camera with `check` ticked.

    Keeps going until `stop` is set or Ctrl+C is pressed.
    """
    if stop is None:
        stop = threading.Event()  # never set, so only Ctrl+C stops it
    running: dict[str, Running] = {}
    said_none = False
    try:
        while not stop.is_set():
            mine = [camera for camera in cameras.all() if check in camera["checks"]]
            wanted = {camera["name"]: camera for camera in mine}
            # Say it once, not every few seconds, so the log stays readable.
            if not wanted and not said_none:
                log.info("No camera has the %s check ticked. Add one on the Cameras page.", check)
            said_none = not wanted
            _update(running, wanted, watch)
            stop.wait(LOOK_AGAIN_SECONDS)
    except KeyboardInterrupt:
        log.info("Stopped.")
    finally:
        for camera in running.values():
            camera.stop.set()


def _update(running: dict[str, Running], wanted: dict[str, dict], watch: Watch) -> None:
    for name in list(running):
        old = running[name].camera
        new = wanted.get(name)
        # Ticking another check changes "checks" but not what this check sees.
        if new is None or (new["area"], new["source"]) != (old["area"], old["source"]):
            running.pop(name).stop.set()
            log.info("Stopped camera %s.", name)

    for name, camera in wanted.items():
        if name not in running:
            running[name] = _start(camera, watch)


def _start(camera: dict, watch: Watch) -> Running:
    stop = threading.Event()
    # daemon=True lets Ctrl+C end the program without waiting for every camera.
    thread = threading.Thread(target=watch, args=(camera, stop), name=camera["name"], daemon=True)
    thread.start()
    return Running(camera, stop)
