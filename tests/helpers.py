"""Helpers shared by the tests: a fake model, a small test video, saved alerts
and running a check program."""

import signal
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import cv2
import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

from safety.event_store import EventStore

PROJECT_FOLDER = Path(__file__).parent.parent

# The person who signs in to the web page in the tests.
USER = {"name": "Asha", "email": "asha@ceat.test", "password": "rubber-and-steel"}

# The fake model takes 64 x 64 images. A real YOLOX model of this size
# gives one row per grid cell: 8x8 + 4x4 + 2x2 = 84 rows.
FAKE_MODEL_SIZE = 64
FAKE_MODEL_ROWS = 84
LABELS = ["fire", "smoke", "steam"]


def empty_rows(label_count: int = len(LABELS)) -> np.ndarray:
    """Model output where nothing is found."""
    return np.zeros((FAKE_MODEL_ROWS, 5 + label_count), dtype=np.float32)


def make_fake_model(path: Path, rows: np.ndarray, names: dict | None = None) -> str:
    """Save an ONNX model that ignores the image and always returns `rows`.

    Its input and output look exactly like a real YOLOX model, so the
    Detector cannot tell the difference. `names` are label names saved in
    the file, the way YOLOv5's export saves them.
    """
    fixed_output = numpy_helper.from_array(rows[np.newaxis].astype(np.float32))
    node = helper.make_node("Constant", inputs=[], outputs=["output"], value=fixed_output)
    image_input = helper.make_tensor_value_info(
        "images", TensorProto.FLOAT, [1, 3, FAKE_MODEL_SIZE, FAKE_MODEL_SIZE]
    )
    model_output = helper.make_tensor_value_info(
        "output", TensorProto.FLOAT, [1, rows.shape[0], rows.shape[1]]
    )
    graph = helper.make_graph([node], "fake_yolox", [image_input], [model_output])
    # Use an older file format, because ONNX Runtime cannot read the newest one yet.
    model = helper.make_model(
        graph, ir_version=10, opset_imports=[helper.make_opsetid("", 13)]
    )
    if names is not None:
        helper.set_model_props(model, {"names": str(names)})
    onnx.save(model, path)
    return str(path)


def make_video(path: Path, frame_count: int, frame_rate: int) -> str:
    """Write a small grey video. Frame number n (counting from 1) has brightness n * 8."""
    frames = [np.full((48, 64, 3), n * 8, dtype=np.uint8) for n in range(1, frame_count + 1)]
    return write_video(path, frames, frame_rate)


def floor_picture(height: int, width: int) -> np.ndarray:
    """A grey concrete floor with a little texture, as a colour picture. Always the same."""
    noise = np.random.default_rng(1).normal(0, 12, (height, width))
    grey = np.clip(120 + cv2.GaussianBlur(noise, (0, 0), 2), 0, 255).astype(np.uint8)
    return cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)


def write_video(path: Path, frames: list[np.ndarray], frame_rate: int) -> str:
    height, width = frames[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(path), fourcc, frame_rate, (width, height))
    for frame in frames:
        writer.write(frame)
    writer.release()
    return str(path)


def at(day: date, hour: int) -> str:
    return datetime.combine(day, datetime.min.time()).replace(hour=hour).isoformat()


def write_events(folder: Path, lines: list[list]) -> EventStore:
    """Save alerts as if the checks had. Each line: time, camera, area, label, score, photo."""
    store = EventStore(folder)
    for time, camera, area, label, score, photo in lines:
        event_id = store.add(datetime.fromisoformat(time), camera, area, label, float(score))
        if photo:
            store.set_photo(event_id, photo)
    return store


def read_alerts(folder: Path) -> list[dict]:
    """Every alert a check saved in `folder`, oldest first, with its event's camera and photo.

    The checks group repeats into events, but tests want to see each alert.
    """
    path = folder / "events.db"
    if not path.exists():
        return []
    query = (
        "SELECT alerts.time, alerts.label, alerts.score, events.camera, events.area,"
        " events.photo FROM alerts JOIN events ON events.id = alerts.event_id"
        " ORDER BY alerts.id"
    )
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(query)]


def listen_to_ctrl_c() -> None:
    """Undo an ignored Ctrl+C in the new program.

    Tests started in the background (with &) ignore Ctrl+C, and a program
    they start would too, so it would never stop.
    """
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def run_check(module: str, settings: Path, camera: str) -> tuple[int, str]:
    """Run a check program until the camera's video ends, then press Ctrl+C.

    A check keeps running after a video ends, waiting for camera changes,
    so the test stops it the way a person would. Returns the exit code and the log.
    """
    process = subprocess.Popen(
        [sys.executable, "-m", module, str(settings)],
        cwd=PROJECT_FOLDER,
        stderr=subprocess.PIPE,
        text=True,
        preexec_fn=listen_to_ctrl_c,
    )
    # Kill it if it hangs, so the test fails instead of waiting for ever.
    timer = threading.Timer(60, process.kill)
    timer.start()
    lines = []
    try:
        for line in process.stderr:
            lines.append(line)
            if f"Video ended for camera {camera}." in line:
                process.send_signal(signal.SIGINT)
        process.wait()
    finally:
        timer.cancel()
    return process.returncode, "".join(lines)
