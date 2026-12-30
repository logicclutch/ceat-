"""Keep a replay ready for every camera that plays a video file.

Every few seconds the keeper reads the camera list. A camera with a video
file gets a replay (see replay.py). Replays are made one at a time, in one
background thread, so the computer stays usable. Old replays, of a video
that changed or a camera that was removed, are deleted. Live cameras get none.
"""

import logging
import shutil
import threading
import time
from pathlib import Path

from safety.camera_list import CameraList, file_name
from safety.camera_sources import source_type
from safety.check_models import BOX_CHECKS, CheckModels
from safety.replay import make_replay, replay_folder

LOOK_AGAIN_SECONDS = 10
MISSING = "The video file is missing."

log = logging.getLogger(__name__)


class ReplayKeeper:
    def __init__(self, root: Path, camera_list: CameraList, models: dict, rules: dict):
        self.root = root
        self.camera_list = camera_list
        self.models = CheckModels(models)  # e.g. {"fire": ..., "ppe": ...} model settings
        self.rules = rules  # the fire check's [rules] settings
        self.lock = threading.Lock()
        # Camera name -> what the page shows: "waiting", "making", "ready" or "failed".
        self.states: dict[str, dict] = {}
        self.ready: dict[str, Path] = {}  # camera name -> its finished replay folder
        self.failed: dict[str, Path] = {}  # camera name -> the replay folder that failed

    def start(self) -> None:
        threading.Thread(target=self._keep_going, name="replays", daemon=True).start()

    def state(self, name: str) -> dict:
        with self.lock:
            return dict(self.states.get(name, {"state": "waiting"}))

    def ready_folder(self, name: str) -> Path | None:
        with self.lock:
            return self.ready.get(name)

    def update(self) -> None:
        """Make the replays that are missing, and delete the old ones."""
        cameras = [c for c in self.camera_list.all() if source_type(c["source"]) == "file"]
        self._delete_old(cameras)
        for camera in cameras:
            try:
                folder = replay_folder(self.root, camera)
            except OSError:
                self._set(camera["name"], {"state": "failed", "text": MISSING})
                continue
            self._make(camera, folder)

    def _keep_going(self) -> None:
        while True:
            try:
                self.update()
            except Exception:
                log.exception("Could not update the replays.")
            time.sleep(LOOK_AGAIN_SECONDS)

    def _make(self, camera: dict, folder: Path) -> None:
        name = camera["name"]
        if self.failed.get(name) == folder:
            return  # it failed before, and the video has not changed
        detectors = {}
        for check in BOX_CHECKS:
            detector = self.models.detector(check) if check in camera["checks"] else None
            if detector is not None:
                detectors[check] = detector
        video_done = (folder / "video.mp4").exists()
        boxes_done = all((folder / f"{check}.json").exists() for check in detectors)
        if not video_done or not boxes_done:
            self._set(name, {"state": "making", "done": 0, "total": 0})
            try:
                make_replay(camera, folder, detectors, self.rules, self._progress(name))
            except (OSError, RuntimeError) as error:
                log.error("Could not make the replay of camera %s: %s", name, error)
                self.failed[name] = folder
                self._set(name, {"state": "failed", "text": str(error)})
                return
        self._set_ready(camera, folder)

    def _set_ready(self, camera: dict, folder: Path) -> None:
        # The version goes into the page's web address for the video, so a new
        # video never gets mixed with pieces of the old one the browser kept.
        boxes = [check for check in BOX_CHECKS if (folder / f"{check}.json").exists()]
        state = {"state": "ready", "boxes": boxes, "version": folder.name}
        problems = self.models.problems(camera["checks"])
        if problems:
            state["problems"] = problems
        with self.lock:
            self.states[camera["name"]] = state
            self.ready[camera["name"]] = folder
        for old in folder.parent.iterdir():
            if old != folder:
                shutil.rmtree(old, ignore_errors=True)  # a replay of the video before

    def _progress(self, name: str):
        def show(done: int, total: int) -> None:
            self._set(name, {"state": "making", "done": done, "total": total})

        return show

    def _set(self, name: str, state: dict) -> None:
        with self.lock:
            self.states[name] = state
            self.ready.pop(name, None)

    def _delete_old(self, cameras: list[dict]) -> None:
        """Delete the replays of cameras that are gone or are now live."""
        names = {camera["name"] for camera in cameras}
        with self.lock:
            for name in list(self.states):
                if name not in names:
                    del self.states[name]
                    self.ready.pop(name, None)
        for name in list(self.failed):
            if name not in names:
                del self.failed[name]
        folders = {file_name(name) for name in names}
        if self.root.exists():
            for folder in self.root.iterdir():
                if folder.name not in folders:
                    shutil.rmtree(folder, ignore_errors=True)
