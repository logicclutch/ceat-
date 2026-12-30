"""The one list of cameras. Check 1 to 4 share it, and the Cameras page edits it.

It is a JSON file, config/cameras.json:
    [{"name": "mixer_1", "area": "Mixing", "source": "rtsp://...", "checks": ["fire", "ppe"]}]

"source" is a video file or an RTSP address. An address can hold a password,
so only the computer user who saved the file can read it, and no message
here ever shows a source.
"""

import copy
import hashlib
import json
import logging
import os
import re
import threading
from pathlib import Path

log = logging.getLogger(__name__)

CHECKS = ("fire", "ppe", "forklift", "exit")
KEYS = {"name", "area", "source", "checks"}
RTSP_PREFIXES = ("rtsp://", "rtsps://")
MAX_NAME = 40
MAX_SOURCE = 1000

# A camera can have any name, like "Mixer 1 (north)". These only break a web
# address: a / splits it, and the browser drops a name that is just . or ..
NOT_IN_ADDRESSES = ("/", ".", "..")

# Names like mixer_1 are already safe as file names, so they are used as they are.
SIMPLE_NAME = re.compile(r"[a-z0-9]+([_-][a-z0-9]+)*")
# Letters, numbers, spaces and . ( ) - _, starting with a letter or number.
AREA = re.compile(r"\w[\w .()-]*")


class CameraList:
    """Gives the cameras, and reads the file again when it changes.

    This is how the checks and the web page see a change made on the
    Cameras page without a restart. Safe to use from many threads at once.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.lock = threading.Lock()
        self.version: tuple[int, int] | None = None
        self.cameras: list[dict] = []

    def all(self) -> list[dict]:
        """The cameras. If the file is broken, the cameras it had before."""
        with self.lock:
            version = self._version()
            if version != self.version:
                self.version = version
                try:
                    self.cameras = load_cameras(self.path)
                except (OSError, ValueError) as error:
                    log.error("%s Keeping the cameras it had before.", error)
            # A copy, so a caller that changes it cannot change the list.
            return copy.deepcopy(self.cameras)

    def by_name(self) -> dict[str, dict]:
        return {camera["name"]: camera for camera in self.all()}

    def areas(self) -> list[str]:
        """Each area once, in the order of the cameras."""
        return list(dict.fromkeys(camera["area"] for camera in self.all()))

    def _version(self) -> tuple[int, int] | None:
        """Changes every time the file is saved. Saving makes a new file, with a new inode."""
        try:
            info = self.path.stat()
        except FileNotFoundError:
            return None
        return info.st_mtime_ns, info.st_ino


def load_cameras(path: Path) -> list[dict]:
    """Return the cameras, or raise ValueError if the file is not right."""
    if not path.exists():
        return []
    try:
        with path.open() as file:
            cameras = json.load(file)
    except json.JSONDecodeError as error:
        # The error says where the file is broken, not what it says.
        raise ValueError(f"{path} is not valid JSON ({error}).") from None

    if not isinstance(cameras, list):
        raise ValueError(f"{path} must hold a list of cameras.")
    names = set()
    for camera in cameras:
        check_camera(camera)
        if camera["name"] in names:
            raise ValueError(f"Two cameras are called {camera['name']}. Names must be different.")
        names.add(camera["name"])
    return cameras


def save_cameras(path: Path, cameras: list[dict]) -> None:
    """Write to a temporary file first, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    # Only the owner can read and write it, because addresses can hold passwords.
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)  # in case an old temporary file had other rights
    with os.fdopen(descriptor, "w") as file:
        json.dump(cameras, file, indent=2)
    os.replace(temporary, path)


def file_name(name: str) -> str:
    """A safe file or folder name for a camera: "Mixer 1" becomes "mixer_1-3f2a9c1e".

    The short code at the end comes from the full name. It keeps "Mixer 1" and
    "mixer 1" apart, because on a Mac they would be the same file.
    """
    if SIMPLE_NAME.fullmatch(name):
        return name
    words = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:MAX_NAME]
    code = hashlib.sha1(name.encode()).hexdigest()[:8]
    return f"{words}-{code}" if words else code


def check_camera(camera: dict) -> None:
    """Raise ValueError with a clear message if the camera is not right."""
    if not (
        isinstance(camera, dict)
        and set(camera) == KEYS
        and all(isinstance(camera[key], str) for key in ("name", "area", "source"))
        and isinstance(camera["checks"], list)
    ):
        raise ValueError("Each camera needs a name, area, source and checks, and nothing else.")

    name = camera["name"]
    if not name.strip() or len(name) > MAX_NAME:
        raise ValueError(f"Type a camera name, at most {MAX_NAME} characters.")
    if "/" in name or name in NOT_IN_ADDRESSES:
        raise ValueError("A camera name can't have a / or be just dots. It goes in web addresses.")

    area = camera["area"]
    if len(area) > MAX_NAME or not AREA.fullmatch(area):
        raise ValueError(
            f"Camera {name}: the area uses letters, numbers, spaces and . ( ) - only, "
            f"e.g. Rubber store. At most {MAX_NAME} characters."
        )

    checks = camera["checks"]
    known = all(check in CHECKS for check in checks)
    if not checks or not known or len(set(checks)) != len(checks):
        raise ValueError(f"Camera {name}: tick at least one check, each one once.")

    source = camera["source"]
    is_file = "://" not in source
    if not source or len(source) > MAX_SOURCE or not (is_file or source.startswith(RTSP_PREFIXES)):
        raise ValueError(f"Camera {name}: the source must be a video file or an rtsp:// address.")
