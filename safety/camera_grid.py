"""Live pictures for the Camera grid page.

The grid can show 16 cameras at once, so it must be cheap: a reader here only
grabs pictures. It runs no model and draws no boxes. Each reader keeps the
newest picture as a small JPEG, a few times a second. A reader that nobody has
asked for in a while stops by itself, so a closed page costs nothing.
"""

import logging
import threading
import time

import cv2

from safety.camera import read_timed_frames

PICTURES_PER_SECOND = 4
PICTURE_WIDTH = 640  # tiles are small, so a smaller picture is enough
JPEG_QUALITY = 70
STOP_AFTER_SECONDS = 30  # stop a reader nobody has asked for in this long
RETRY_SECONDS = 30  # try a camera that failed again after this long

log = logging.getLogger(__name__)


class GridViews:
    """One picture reader per camera, started on the first ask."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.readers: dict[str, GridReader] = {}

    def picture(self, camera: dict) -> tuple[str, bytes | None]:
        """The camera's state ("connecting", "live" or "failed") and newest JPEG."""
        with self.lock:
            reader = self.readers.get(camera["name"])
            # A changed source, or a reader that stopped, gets a fresh start.
            if reader is None or reader.source != camera["source"] or reader.stopped():
                if reader is not None:
                    reader.stop.set()
                reader = GridReader(camera["name"], camera["source"])
                self.readers[camera["name"]] = reader
                reader.start()
        return reader.newest()

    def stop_all(self) -> None:
        with self.lock:
            for reader in self.readers.values():
                reader.stop.set()
            self.readers.clear()


class GridReader:
    def __init__(self, name: str, source: str):
        self.name = name
        self.source = source
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.jpeg: bytes | None = None
        self.failed = False
        self.failed_at = 0.0
        self.asked = time.monotonic()

    def start(self) -> None:
        threading.Thread(target=self._read, name=f"Grid {self.name}", daemon=True).start()

    def stopped(self) -> bool:
        """True when a new reader should take over: this one ended, or failed a while ago."""
        if not self.stop.is_set():
            return False
        return not self.failed or time.monotonic() - self.failed_at > RETRY_SECONDS

    def newest(self) -> tuple[str, bytes | None]:
        with self.lock:
            self.asked = time.monotonic()
            if self.jpeg is not None:
                return "live", self.jpeg
            return ("failed" if self.failed else "connecting"), None

    def _read(self) -> None:
        try:
            # loop=True: a video file plays again at its end, like a camera that never stops.
            frames = read_timed_frames(self.source, PICTURES_PER_SECOND, self.stop, loop=True)
            for _, frame in frames:
                self._keep(frame)
                if time.monotonic() - self.asked > STOP_AFTER_SECONDS:
                    break
        except (OSError, ValueError):
            # The source is not logged, because a live address can hold a password.
            log.warning("The grid could not read camera %s.", self.name)
            with self.lock:
                self.failed = True
                self.failed_at = time.monotonic()
        finally:
            self.stop.set()

    def _keep(self, frame) -> None:
        height, width = frame.shape[:2]
        if width > PICTURE_WIDTH:
            size = (PICTURE_WIDTH, round(height * PICTURE_WIDTH / width))
            frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if ok:
            with self.lock:
                self.jpeg = jpeg.tobytes()
