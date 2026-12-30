"""Small JSON files that the web page edits, with a list for each camera.

Two files have this shape:
  - restricted areas, for Check 2:
        {"mixer_1": [{"name": "Mixer 1 rollers", "points": [[0.1, 0.2], ...]}]}
  - floor maps, for Check 3:
        {"warehouse_1": [{"picture": [0.12, 0.85], "floor": [0.0, 0.0]}, ...]}
"""

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger(__name__)


def load_lists(path: Path) -> dict[str, list[dict]]:
    if not path.exists():
        return {}
    with path.open() as file:
        return json.load(file)


def save_lists(path: Path, lists: dict[str, list[dict]]) -> None:
    """Write to a temporary file first, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as file:
        json.dump(lists, file, indent=2)
    os.replace(temporary, path)


class CameraFile:
    """Gives the list for a camera, and reads the file again when it changes.

    This means changes saved on the web page start working without a restart.
    Safe to use from several camera threads at once.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.changed_at: int | None = None
        self.lists: dict[str, list[dict]] = {}

    def for_camera(self, camera: str) -> list[dict]:
        with self.lock:
            changed_at = self.path.stat().st_mtime_ns if self.path.exists() else None
            if changed_at != self.changed_at:
                self.changed_at = changed_at
                self._read()
            return self.lists.get(camera, [])

    def _read(self) -> None:
        try:
            self.lists = load_lists(self.path)
        except json.JSONDecodeError as error:
            log.error("File %s is broken (%s). Keeping what it said before.", self.path, error)
