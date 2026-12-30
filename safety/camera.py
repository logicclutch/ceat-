"""Read frames from a video file or a live camera.

We do not need every frame. Smoke builds up over seconds and people move
slowly, so checking 2 or 3 frames a second is enough, and saves a lot of CPU.
"""

import logging
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

LIVE_PREFIXES = ("rtsp://", "rtsps://", "http://", "https://")
RECONNECT_SECONDS = 5
# Used when a camera does not report its frame rate. Most IP cameras send 25.
DEFAULT_FRAME_RATE = 25
# Give up on a camera that does not answer, or stops sending, within 5 seconds.
# Without this, a camera that is switched off can keep a check or the web page
# waiting for a long time.
TIME_LIMITS = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000]

# Ask RTSP cameras to send video over TCP. Over UDP, the default, a busy
# network loses pieces of pictures, and the detector gets grey smeared frames.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


def read_frames(
    source: str,
    checks_per_second: float,
    stop: threading.Event | None = None,
    loop: bool = False,
) -> Iterator[np.ndarray]:
    """Give back about `checks_per_second` frames for each second of video.

    A live camera (rtsp:// or http://) is opened again if the stream drops,
    so it keeps going until `stop` is set or the program stops. A video file
    stops at its end, or when `stop` is set.

    With `loop`, a video file acts like a live camera: it plays at its real
    speed and starts again at its end, so it never ends.
    """
    for _, frame in read_timed_frames(source, checks_per_second, stop, loop):
        yield frame


def read_timed_frames(
    source: str,
    checks_per_second: float,
    stop: threading.Event | None = None,
    loop: bool = False,
) -> Iterator[tuple[float, np.ndarray]]:
    """Like read_frames, but also give each frame's time in the video, in seconds.

    Check 3 needs the time to work out speeds. It comes from the frame number,
    not the clock, so it is right even when a video file is read faster than
    real time. After a live camera reconnects, or a looped video starts again,
    the time carries on from before.
    """
    if stop is None:
        stop = threading.Event()  # never set, so only the end of the video stops it
    is_live = source.startswith(LIVE_PREFIXES)
    if not is_live and not Path(source).is_file():
        raise FileNotFoundError(f"Video file not found: {source}")

    start = 0.0  # the time at the start of this connection
    while not stop.is_set():
        capture = open_video(source)
        seconds = 0.0
        if capture.isOpened():
            try:
                frames = every_nth_frame(capture, checks_per_second)
                if loop and not is_live:
                    frames = _at_real_speed(frames, stop)
                for seconds, frame in frames:
                    if stop.is_set():
                        return
                    yield start + seconds, frame
            finally:
                capture.release()
        elif not is_live:
            raise ValueError(f"Cannot open video file: {source}")

        if not is_live:
            if not loop or stop.is_set():
                return
            if seconds == 0.0:
                # Without this, a video with no checked frame would restart for ever, very fast.
                raise ValueError(f"Video file is too short for one check: {source}")
            start += seconds
            continue
        # The source is not logged, because a live address can hold a password.
        log.warning("No video from the camera. Trying again in %d seconds.", RECONNECT_SECONDS)
        stop.wait(RECONNECT_SECONDS)
        start += seconds + RECONNECT_SECONDS


def loops_videos(settings: dict) -> bool:
    """The check settings' [cameras] loop_videos. Left out means False."""
    loop = settings["cameras"].get("loop_videos", False)
    if not isinstance(loop, bool):
        raise ValueError("[cameras] loop_videos must be true or false.")
    return loop


def open_video(source: str) -> cv2.VideoCapture:
    return cv2.VideoCapture(source, cv2.CAP_FFMPEG, TIME_LIMITS)


def grab_frame(source: str) -> np.ndarray | None:
    """Return one frame from a camera or video file, or None if there is no picture."""
    capture = open_video(source)
    try:
        ok, frame = capture.read()
    finally:
        capture.release()
    return frame if ok else None


def every_nth_frame(
    capture: cv2.VideoCapture, checks_per_second: float
) -> Iterator[tuple[float, np.ndarray]]:
    """Give back every Nth frame, with its time in seconds, until the stream ends."""
    frame_rate = _frame_rate(capture)
    step = max(1, round(frame_rate / checks_per_second))
    frame_number = 0
    while capture.grab():
        frame_number += 1
        if frame_number % step == 0:
            ok, frame = capture.retrieve()
            if ok:
                yield frame_number / frame_rate, frame


def _at_real_speed(
    frames: Iterator[tuple[float, np.ndarray]], stop: threading.Event
) -> Iterator[tuple[float, np.ndarray]]:
    """Hold each frame back until its time in the video has passed on the clock."""
    began = time.monotonic()
    for seconds, frame in frames:
        if stop.wait(max(0.0, began + seconds - time.monotonic())):
            return
        yield seconds, frame


def _frame_rate(capture: cv2.VideoCapture) -> float:
    rate = capture.get(cv2.CAP_PROP_FPS)
    if 1 <= rate <= 120:
        return rate
    log.warning("Camera reports a frame rate of %s. Using %d instead.", rate, DEFAULT_FRAME_RATE)
    return DEFAULT_FRAME_RATE
