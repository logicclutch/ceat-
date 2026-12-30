import copy
import json
import tomllib
from pathlib import Path

import numpy as np
import pytest

from safety.camera_files import CameraFile
from safety.clear_photos import clear_photo_path, save_clear_photo
from safety.detector import Detection
from safety.camera_list import save_cameras
from safety.events import EventLog
from safety.exit_check import check_settings, shrink, watch_camera
from tests.helpers import (
    empty_rows,
    floor_picture,
    make_fake_model,
    read_alerts,
    run_check,
    write_video,
)

PROJECT_FOLDER = Path(__file__).parent.parent
HEIGHT, WIDTH = 120, 160

SETTINGS = {
    "people_model": {
        "path": "people_forklifts.onnx",
        "labels": ["person", "forklift"],
        "min_score": 0.5,
    },
    "rules": {
        "seconds_between_checks": 0.1,
        "picture_width": 160,
        "changed_below": 0.5,
        "blocked_part": 0.3,
        "min_visible": 0.5,
        "whole_view_limit": 0.6,
        "window": 4,
        "needed_hits": 3,
    },
    "exit_zones": {"path": "exit_zones.json"},
    "clear_photos": {"folder": "clear_photos"},
    "events": {"folder": "events"},
    "cameras": {"path": "cameras.json"},
}

# The exit zone is the middle of the picture: x from 40 to 120, y from 30 to 90.
EXIT_ZONE = {"name": "Exit 1", "points": [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]}


def floor():
    return floor_picture(HEIGHT, WIDTH)


def with_box(left, top, right, bottom, brightness=70):
    picture = floor()
    picture[top:bottom, left:right] = brightness
    return picture


PALLET = with_box(50, 40, 110, 80)  # covers half the exit zone
DARK = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)


class NoPeople:
    """Stands in for the model when nobody is in the picture. Counts its calls."""

    def __init__(self):
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        return []


class ScriptedDetector:
    """Stands in for the model: gives back the next list of detections at each check."""

    def __init__(self, script):
        self.script = iter(script)

    def detect(self, frame):
        return next(self.script)


def run_camera(tmp_path, frames, detector=None, zones=(EXIT_ZONE,), has_clear_photo=True):
    """Run Check 4 on a video made of `frames`, one check per frame. Return the alerts."""
    zones_path = tmp_path / "exit_zones.json"
    zones_path.write_text(json.dumps({"dock_1": list(zones)}))
    photo_folder = tmp_path / "clear_photos"
    if has_clear_photo:
        save_clear_photo(clear_photo_path(photo_folder, "dock_1"), floor())
    video = write_video(tmp_path / "dock.avi", frames, frame_rate=10)
    camera = {"name": "dock_1", "area": "Warehouse", "source": video}
    event_log = EventLog(str(tmp_path / "events"))

    zone_file = CameraFile(zones_path)
    watch_camera(camera, SETTINGS, detector or NoPeople(), zone_file, photo_folder, event_log)
    return read_alerts(tmp_path / "events")


def test_a_pallet_left_in_an_exit_alerts_once(tmp_path):
    events = run_camera(tmp_path, [floor()] * 3 + [PALLET] * 10)

    assert [event["label"] for event in events] == ["blocked: Exit 1"]
    # The score is how much of the zone is blocked. The pallet covers half of it,
    # and SSIM also marks a few pixels around the pallet's edge.
    assert 0.5 <= float(events[0]["score"]) <= 0.7
    assert Path(events[0]["photo"]).exists()


def test_a_pallet_moved_through_quickly_does_not_alert(tmp_path):
    frames = [floor()] * 3 + [PALLET] * 2 + [floor()] * 8

    assert run_camera(tmp_path, frames) == []


PERSON_BOX = (55, 32, 85, 88)  # changes 44% of the exit zone, if not hidden
PERSON = with_box(*PERSON_BOX, brightness=40)


def test_a_person_standing_in_the_exit_does_not_alert(tmp_path):
    script = [[Detection("person", 0.9, PERSON_BOX)]] * 10

    assert run_camera(tmp_path, [PERSON] * 10, ScriptedDetector(script)) == []


def test_without_the_people_model_the_same_person_would_alert(tmp_path):
    # Shows the test above only passes because the person is hidden.
    events = run_camera(tmp_path, [PERSON] * 10, NoPeople())

    assert [event["label"] for event in events] == ["blocked: Exit 1"]


def test_lights_going_off_is_not_a_blocked_exit(tmp_path):
    assert run_camera(tmp_path, [floor()] * 2 + [DARK] * 10) == []


def test_a_camera_without_a_clear_photo_is_not_checked(tmp_path):
    detector = NoPeople()

    assert run_camera(tmp_path, [PALLET] * 10, detector, has_clear_photo=False) == []
    assert detector.calls == 0


def test_a_camera_without_exit_zones_is_not_checked(tmp_path):
    detector = NoPeople()

    assert run_camera(tmp_path, [PALLET] * 10, detector, zones=()) == []
    assert detector.calls == 0


def test_shrink_keeps_the_shape_of_the_picture():
    big = np.zeros((720, 1280, 3), dtype=np.uint8)
    small = np.zeros((120, 160, 3), dtype=np.uint8)

    assert shrink(big, 640).shape == (360, 640, 3)
    assert shrink(small, 640) is small


def test_example_settings_pass_the_settings_check():
    with open(PROJECT_FOLDER / "config" / "exit_check.toml", "rb") as file:
        settings = tomllib.load(file)

    check_settings(settings)
    assert set(settings["rules"]) == set(SETTINGS["rules"])


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda s: s["people_model"].update(labels=["forklift"]), "person"),
        (lambda s: s["rules"].update(blocked_part=0), "blocked_part"),
        (lambda s: s["rules"].update(changed_below=1.5), "changed_below"),
        (lambda s: s["rules"].update(needed_hits=5), "needed_hits"),
        (lambda s: s["rules"].update(seconds_between_checks=0), "seconds_between_checks"),
    ],
    ids=[
        "no-person-label",
        "zero-blocked-part",
        "changed-below-over-1",
        "needed-hits-over-window",
        "no-time-between-checks",
    ],
)
def test_settings_check_stops_bad_settings(change, message):
    settings = copy.deepcopy(SETTINGS)
    change(settings)

    with pytest.raises(ValueError, match=message):
        check_settings(settings)


def one_person():
    """Fake model: a person box (8, 8, 16, 16) in its 64 x 64 input."""
    rows = empty_rows(label_count=2)
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.9, 0.0]
    return rows


def test_program_runs_from_the_command_line(tmp_path):
    model = make_fake_model(tmp_path / "people_forklifts.onnx", one_person())
    video = write_video(tmp_path / "dock.avi", [floor()] * 3 + [PALLET] * 10, frame_rate=10)
    zones_path = tmp_path / "exit_zones.json"
    zones_path.write_text(json.dumps({"dock_1": [EXIT_ZONE]}))
    photo_folder = tmp_path / "clear_photos"
    save_clear_photo(clear_photo_path(photo_folder, "dock_1"), floor())
    cameras = tmp_path / "cameras.json"
    save_cameras(
        cameras,
        [{"name": "dock_1", "area": "Warehouse", "source": video, "checks": ["exit"]}],
    )
    settings = tmp_path / "settings.toml"
    settings.write_text(
        f"""
[people_model]
path = '{model}'
labels = ["person", "forklift"]
min_score = 0.5

[rules]
seconds_between_checks = 0.1
picture_width = 160
changed_below = 0.5
blocked_part = 0.3
min_visible = 0.5
whole_view_limit = 0.6
window = 4
needed_hits = 3

[exit_zones]
path = '{zones_path}'

[clear_photos]
folder = '{photo_folder}'

[events]
folder = '{tmp_path / "events"}'

[cameras]
path = '{cameras}'
"""
    )

    code, output = run_check("safety.exit_check", settings, "dock_1")

    assert code == 0, output
    assert "ALERT: blocked: Exit 1 on camera dock_1" in output
