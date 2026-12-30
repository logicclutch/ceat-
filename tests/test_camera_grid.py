import time

import cv2
import numpy as np

from safety import camera_grid
from safety.camera_grid import GridViews
from tests.helpers import make_video, write_video


def wait_for_picture(views, camera, seconds=5.0):
    """Ask like the page does until the camera is no longer connecting."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        state, jpeg = views.picture(camera)
        if state != "connecting":
            return state, jpeg
        time.sleep(0.05)
    return state, jpeg


def test_a_video_file_gives_a_live_jpeg(tmp_path):
    camera = {"name": "mixer_1", "source": make_video(tmp_path / "a.avi", 20, 10)}
    views = GridViews()
    try:
        state, jpeg = wait_for_picture(views, camera)
    finally:
        views.stop_all()
    assert state == "live"
    assert cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR) is not None


def test_a_missing_file_fails(tmp_path):
    camera = {"name": "press_4", "source": str(tmp_path / "missing.mp4")}
    views = GridViews()
    try:
        state, jpeg = wait_for_picture(views, camera)
    finally:
        views.stop_all()
    assert (state, jpeg) == ("failed", None)


def test_a_wide_picture_is_made_smaller(tmp_path):
    frames = [np.full((360, 1280, 3), 100, np.uint8) for _ in range(10)]
    camera = {"name": "wide", "source": write_video(tmp_path / "wide.avi", frames, 10)}
    views = GridViews()
    try:
        _, jpeg = wait_for_picture(views, camera)
    finally:
        views.stop_all()
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[:2] == (180, camera_grid.PICTURE_WIDTH)


def test_a_new_source_starts_a_new_reader(tmp_path):
    views = GridViews()
    try:
        first = {"name": "cam", "source": make_video(tmp_path / "a.avi", 20, 10)}
        views.picture(first)
        old = views.readers["cam"]
        moved = {"name": "cam", "source": make_video(tmp_path / "b.avi", 20, 10)}
        views.picture(moved)
        assert views.readers["cam"] is not old
        assert old.stop.is_set()
    finally:
        views.stop_all()


def test_a_failed_camera_is_tried_again_later(tmp_path, monkeypatch):
    camera = {"name": "press_4", "source": str(tmp_path / "missing.mp4")}
    views = GridViews()
    try:
        wait_for_picture(views, camera)
        failed = views.readers["press_4"]
        views.picture(camera)
        assert views.readers["press_4"] is failed  # too soon to try again

        monkeypatch.setattr(camera_grid, "RETRY_SECONDS", 0)
        views.picture(camera)
        assert views.readers["press_4"] is not failed
    finally:
        views.stop_all()


def test_the_grid_lists_cameras_without_sources(client):
    response = client.get("/api/grid")
    assert response.status_code == 200
    assert response.json()["data"] == [
        {"name": "mixer_1", "area": "Mixing"},
        {"name": "press_4", "area": "Curing"},
        {"name": "dock_1", "area": "Warehouse"},
    ]


def test_a_camera_picture_is_a_jpeg(client):
    end = time.monotonic() + 5
    while True:
        response = client.get("/api/grid/mixer_1/picture")
        if response.status_code == 200 or time.monotonic() > end:
            break
        assert response.headers["x-grid-state"] == "connecting"
        time.sleep(0.05)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"


def test_a_broken_camera_says_so(client):
    end = time.monotonic() + 5
    while True:
        response = client.get("/api/grid/press_4/picture")
        if response.headers.get("x-grid-state") != "connecting" or time.monotonic() > end:
            break
        time.sleep(0.05)
    assert response.status_code == 503
    assert response.headers["x-grid-state"] == "failed"


def test_an_unknown_camera_is_not_found(client):
    assert client.get("/api/grid/nobody/picture").status_code == 404


def test_the_grid_needs_a_sign_in(stranger):
    assert stranger.get("/api/grid").status_code == 401
    assert stranger.get("/api/grid/mixer_1/picture").status_code == 401
