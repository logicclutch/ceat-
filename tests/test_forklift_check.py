import copy
import json
import tomllib
from pathlib import Path

import pytest

from safety.camera_files import CameraFile
from safety.detector import Detection
from safety.camera_list import save_cameras
from safety.events import EventLog
from safety.floor_map import make_floor_map
from safety.forklift_check import check_settings, feet_on_floor, is_riding, near_side, watch_camera
from tests.helpers import empty_rows, make_fake_model, make_video, read_alerts, run_check

PROJECT_FOLDER = Path(__file__).parent.parent
LABELS = ["person", "forklift"]

# The whole picture is a 10 m x 10 m patch of floor, seen from straight above.
# Test videos are 64 x 48 pixels, so 6.4 pixels across is 1 m.
TOP_DOWN = [
    {"picture": [0, 0], "floor": [0, 0]},
    {"picture": [1, 0], "floor": [10, 0]},
    {"picture": [1, 1], "floor": [10, 10]},
    {"picture": [0, 1], "floor": [0, 10]},
]

SETTINGS = {
    "model": {"path": "people_forklifts.onnx", "labels": LABELS, "min_score": 0.5},
    "rules": {
        "checks_per_second": 10,
        "near_metres": 2.0,
        "look_ahead_seconds": 0.0,
        "forklift_moving_speed": 0.5,
        "speed_seconds": 1.0,
        "window": 3,
        "needed_hits": 2,
        "track_max_move": 0.6,
        "track_forget_after": 6,
        "forklift_length": 3.2,
        "forklift_width": 1.5,
    },
    "floor_maps": {"path": "floor_maps.json"},
    "events": {"folder": "events"},
    "cameras": {"path": "cameras.json"},
}

FORKLIFT = Detection("forklift", 0.8, (20, 10, 40, 40))  # 30 pixels tall


def test_the_driver_is_riding_the_forklift():
    driver = (26, 12, 34, 28)  # feet well above the bottom of the forklift box

    assert is_riding(driver, [FORKLIFT])


def test_a_person_in_front_of_the_forks_is_not_riding():
    in_front = (26, 15, 34, 39)  # feet near the bottom edge of the forklift box

    assert not is_riding(in_front, [FORKLIFT])


def test_a_person_beside_the_forklift_is_not_riding():
    assert not is_riding((45, 12, 52, 38), [FORKLIFT])


def test_feet_and_near_side_are_put_on_the_floor():
    floor_map = make_floor_map(TOP_DOWN)

    feet = feet_on_floor((28, 10, 36, 24), (64, 48), floor_map)
    near = near_side((0, 0, 32, 48), (64, 48), floor_map)

    assert feet == pytest.approx((5, 5))  # the middle of the picture
    assert near.middle == pytest.approx((2.5, 10))  # the middle of the box's bottom edge
    assert near.away == pytest.approx((0, -1))  # up the picture


def test_away_from_the_camera_follows_the_picture_not_the_floor_numbers():
    # Floor y now grows up the picture instead of down it.
    upside_down = [
        {"picture": point["picture"], "floor": [point["floor"][0], 10 - point["floor"][1]]}
        for point in TOP_DOWN
    ]

    near = near_side((0, 0, 32, 48), (64, 48), make_floor_map(upside_down))

    assert near.away == pytest.approx((0, 1))


class ScriptedDetector:
    """Stands in for the model: gives back the next list of detections at each check."""

    def __init__(self, script):
        self.script = iter(script)

    def detect(self, frame):
        return next(self.script)


def person(box):
    return Detection("person", 0.9, box)


def forklift(box):
    return Detection("forklift", 0.8, box)


def read_event_labels(folder):
    return [alert["label"] for alert in read_alerts(folder)]


def run_camera(tmp_path, script, floor_points=TOP_DOWN):
    """Run Check 3 on a 30-frame test video, one check per frame, and return the alert labels."""
    floor_path = tmp_path / "floor_maps.json"
    floor_path.write_text(json.dumps({"dock_1": floor_points}))
    video = make_video(tmp_path / "dock.avi", frame_count=30, frame_rate=10)
    camera = {"name": "dock_1", "area": "Warehouse", "source": video}
    event_log = EventLog(str(tmp_path / "events"))

    watch_camera(camera, SETTINGS, ScriptedDetector(script), CameraFile(floor_path), event_log)
    return read_event_labels(tmp_path / "events")


# A person standing still with their feet at (32, 40), and a forklift 10 pixels
# wide whose front edge is on the same line, at y = 40.
STANDING = person((30, 10, 34, 40))


def test_a_forklift_driving_close_to_a_person_alerts_once(tmp_path):
    # The forklift drives right, 1 pixel a check (about 1.6 m/s), and passes the person.
    script = [[forklift((x, 20, x + 10, 40)), STANDING] for x in range(30)]

    labels = run_camera(tmp_path, script)

    # Driving across, the forklift reaches 1.6 m (half its length) ahead of its box's middle.
    # The gap first goes under 2 m at x = 4 (1.99 m). The second check, at x = 5, alerts.
    assert labels == ["near-miss: 1.8 m"]


def test_a_forklift_driving_away_alerts_for_a_person_in_front_of_its_forks(tmp_path):
    # The forklift drives up the picture, away from the camera, 1 pixel a check.
    # The person stands ahead of it with their feet at (32, 6), 1.25 m from the top.
    script = [[forklift((27, y - 10, 37, y)), person((30, 0, 34, 6))] for y in range(47, 17, -1)]

    labels = run_camera(tmp_path, script)

    # The forks are 3.2 m past the bottom of the box. The gap first goes under 2 m
    # at y = 30 (1.8 m). The second check, at y = 29, alerts. Without the forklift's
    # length the gap there would be 4.8 m, and nothing would alert.
    assert labels == ["near-miss: 1.6 m"]


def test_a_stopped_forklift_next_to_a_person_does_not_alert(tmp_path):
    script = [[forklift((20, 20, 30, 40)), STANDING]] * 30

    assert run_camera(tmp_path, script) == []


def test_the_driver_does_not_alert(tmp_path):
    script = [
        [forklift((x, 20, x + 10, 40)), person((x + 3, 21, x + 7, 32))] for x in range(30)
    ]

    assert run_camera(tmp_path, script) == []


def test_a_camera_with_no_floor_map_is_not_checked(tmp_path):
    # An empty script: the test fails if the check asks the model for anything.
    assert run_camera(tmp_path, script=[], floor_points=[]) == []


def test_a_broken_floor_map_is_not_used(tmp_path):
    all_on_one_line = [{"picture": [x, 0.5], "floor": [x * 10, 0]} for x in (0.1, 0.3, 0.5, 0.7)]

    assert run_camera(tmp_path, script=[], floor_points=all_on_one_line) == []


def test_example_settings_pass_the_settings_check():
    with open(PROJECT_FOLDER / "config" / "forklift_check.toml", "rb") as file:
        settings = tomllib.load(file)

    check_settings(settings)
    assert set(settings["rules"]) == set(SETTINGS["rules"])


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda s: s["model"].update(labels=["person"]), "forklift"),
        (lambda s: s["model"].update(labels=["forklift"]), "person"),
        (lambda s: s["rules"].update(forklift_length=0), "forklift_length"),
        (lambda s: s["rules"].update(forklift_width=-1.2), "forklift_width"),
    ],
    ids=["no-forklift-label", "no-person-label", "no-length", "below-zero-width"],
)
def test_settings_check_stops_bad_settings(change, message):
    settings = copy.deepcopy(SETTINGS)
    change(settings)

    with pytest.raises(ValueError, match=message):
        check_settings(settings)


def person_and_forklift_side_by_side():
    """Fake model: a person box (8, 8, 16, 16) and a forklift box (16, 8, 24, 16)."""
    rows = empty_rows(len(LABELS))
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.9, 0.0]
    rows[10] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9]
    return rows


def test_program_runs_from_the_command_line(tmp_path):
    model = make_fake_model(tmp_path / "people_forklifts.onnx", person_and_forklift_side_by_side())
    video = make_video(tmp_path / "dock.avi", frame_count=10, frame_rate=10)
    floor_path = tmp_path / "floor_maps.json"
    floor_path.write_text(json.dumps({"dock_1": TOP_DOWN}))
    cameras = tmp_path / "cameras.json"
    save_cameras(
        cameras,
        [{"name": "dock_1", "area": "Warehouse", "source": video, "checks": ["forklift"]}],
    )
    settings = tmp_path / "settings.toml"
    # The fake model's boxes never move, so "moving" starts at 0 m/s here.
    settings.write_text(
        f"""
[model]
path = '{model}'
labels = ["person", "forklift"]
min_score = 0.5

[rules]
checks_per_second = 10
near_metres = 2.0
look_ahead_seconds = 0.0
forklift_moving_speed = 0.0
speed_seconds = 1.0
window = 3
needed_hits = 2
track_max_move = 0.6
track_forget_after = 6
forklift_length = 3.2
forklift_width = 1.5

[floor_maps]
path = '{floor_path}'

[events]
folder = '{tmp_path / "events"}'

[cameras]
path = '{cameras}'
"""
    )

    code, output = run_check("safety.forklift_check", settings, "dock_1")

    assert code == 0, output
    # The forklift never moves, so it is taken to face away from the camera, 1.5 m wide.
    # Its middle is at x = 20 and the feet at x = 12: 1.25 m apart. Minus half its width: 0.5 m.
    assert "ALERT: near-miss: 0.5 m on camera dock_1" in output
    assert read_event_labels(tmp_path / "events") == ["near-miss: 0.5 m"]
