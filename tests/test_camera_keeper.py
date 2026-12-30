import threading
import time

import pytest

from safety import camera_keeper
from safety.camera_keeper import keep_watching
from safety.camera_list import CameraList, save_cameras

MIXER = {"name": "mixer_1", "area": "Mixing", "source": "mixer.mp4", "checks": ["fire", "ppe"]}
PRESS = {"name": "press_4", "area": "Curing", "source": "press.mp4", "checks": ["fire"]}
DOCK = {"name": "dock_1", "area": "Warehouse", "source": "dock.mp4", "checks": ["exit"]}


def wait_until(condition, seconds=3):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.01)


class FakeWatch:
    """Stands in for a check's watch_camera. Notes which cameras start and stop."""

    def __init__(self, video_seconds=None):
        self.video_seconds = video_seconds  # None means a live camera that never ends
        self.lock = threading.Lock()
        self.started = []
        self.stopped = []

    def __call__(self, camera, stop):
        with self.lock:
            self.started.append(camera)
        stop.wait(self.video_seconds)
        with self.lock:
            self.stopped.append(camera["name"])

    def started_names(self):
        with self.lock:
            return sorted(camera["name"] for camera in self.started)

    def stopped_names(self):
        with self.lock:
            return sorted(self.stopped)


@pytest.fixture
def keeper(tmp_path, monkeypatch):
    """Runs keep_watching for the fire check, looking at the list often."""
    monkeypatch.setattr(camera_keeper, "LOOK_AGAIN_SECONDS", 0.02)
    path = tmp_path / "cameras.json"
    stop = threading.Event()
    running = []

    def start(cameras, watch):
        save_cameras(path, cameras)
        args = (CameraList(path), "fire", watch, stop)
        thread = threading.Thread(target=keep_watching, args=args)
        thread.start()
        running.append(thread)
        return path

    yield start
    stop.set()
    for thread in running:
        thread.join(timeout=3)


def test_only_cameras_with_the_check_ticked_start(keeper):
    watch = FakeWatch()

    keeper([MIXER, PRESS, DOCK], watch)

    wait_until(lambda: watch.started_names() == ["mixer_1", "press_4"])


def test_a_new_camera_starts(keeper):
    watch = FakeWatch()
    path = keeper([MIXER], watch)
    wait_until(lambda: watch.started_names() == ["mixer_1"])

    save_cameras(path, [MIXER, PRESS])

    wait_until(lambda: watch.started_names() == ["mixer_1", "press_4"])
    assert watch.stopped_names() == []


def test_a_removed_camera_stops(keeper):
    watch = FakeWatch()
    path = keeper([MIXER, PRESS], watch)
    wait_until(lambda: watch.started_names() == ["mixer_1", "press_4"])

    save_cameras(path, [MIXER])

    wait_until(lambda: watch.stopped_names() == ["press_4"])


def test_unticking_the_check_stops_the_camera(keeper):
    watch = FakeWatch()
    path = keeper([MIXER], watch)
    wait_until(lambda: watch.started_names() == ["mixer_1"])

    save_cameras(path, [{**MIXER, "checks": ["ppe"]}])

    wait_until(lambda: watch.stopped_names() == ["mixer_1"])


def test_a_changed_camera_starts_again_with_its_new_source(keeper):
    watch = FakeWatch()
    path = keeper([MIXER], watch)
    wait_until(lambda: len(watch.started) == 1)

    save_cameras(path, [{**MIXER, "source": "rtsp://10.0.0.5/live"}])

    wait_until(lambda: len(watch.started) == 2)
    assert watch.stopped_names() == ["mixer_1"]
    assert watch.started[1]["source"] == "rtsp://10.0.0.5/live"


def test_ticking_another_check_does_not_restart_the_camera(keeper):
    watch = FakeWatch()
    path = keeper([MIXER], watch)
    wait_until(lambda: len(watch.started) == 1)

    save_cameras(path, [{**MIXER, "checks": ["fire", "ppe", "exit"]}, PRESS])

    wait_until(lambda: watch.started_names() == ["mixer_1", "press_4"])
    assert watch.stopped_names() == []


def test_a_video_that_ended_is_not_played_again(keeper):
    watch = FakeWatch(video_seconds=0)
    keeper([MIXER], watch)
    wait_until(lambda: watch.stopped_names() == ["mixer_1"])

    time.sleep(0.1)  # time for a few more looks at the list

    assert watch.started_names() == ["mixer_1"]


def test_stopping_the_keeper_stops_every_camera(tmp_path, monkeypatch):
    monkeypatch.setattr(camera_keeper, "LOOK_AGAIN_SECONDS", 0.02)
    path = tmp_path / "cameras.json"
    save_cameras(path, [MIXER, PRESS])
    watch = FakeWatch()
    stop = threading.Event()
    thread = threading.Thread(target=keep_watching, args=(CameraList(path), "fire", watch, stop))
    thread.start()
    wait_until(lambda: watch.started_names() == ["mixer_1", "press_4"])

    stop.set()

    thread.join(timeout=3)
    assert not thread.is_alive()
    wait_until(lambda: watch.stopped_names() == ["mixer_1", "press_4"])


def test_no_camera_for_the_check_is_said_once(keeper, caplog):
    caplog.set_level("INFO", logger="safety.camera_keeper")
    watch = FakeWatch()

    path = keeper([DOCK], watch)
    wait_until(lambda: "No camera has the fire check ticked" in caplog.text)
    time.sleep(0.1)  # a few more looks at the list
    save_cameras(path, [DOCK, PRESS])
    wait_until(lambda: watch.started_names() == ["press_4"])

    assert caplog.text.count("No camera has the fire check ticked") == 1
