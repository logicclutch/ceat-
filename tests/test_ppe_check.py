import copy
import json
import tomllib
from pathlib import Path

import numpy as np
import pytest

from safety.detector import Detection, Detector
from safety.events import EventLog
from safety.ppe_check import check_settings, find_zone_problems, watch_camera, worn_by
from safety.camera_files import CameraFile
from safety.camera_list import save_cameras
from tests.helpers import empty_rows, make_fake_model, make_video, read_alerts, run_check

PROJECT_FOLDER = Path(__file__).parent.parent
LABELS = ["person", "head", "helmet", "safety-vest"]
WHOLE_PICTURE = [[0, 0], [1, 0], [1, 1], [0, 1]]

SETTINGS = {
    "model": {"path": "ppe.onnx", "labels": LABELS, "min_score": 0.5},
    "rules": {
        "checks_per_second": 2,
        "min_person_height": 5,
        "zone_window": 3,
        "zone_needed_hits": 2,
        "ppe_window": 4,
        "ppe_needed_hits": 3,
        "track_max_move": 0.6,
        "track_forget_after": 6,
    },
    "zones": {"path": "zones.json"},
    "events": {"folder": "events"},
    "areas": {"Mixing": ["helmet", "vest"]},
    "cameras": {"path": "cameras.json"},
}


# log(0.25): the model gives log sizes, so this makes a box a quarter of a cell.
QUARTER_CELL = -1.3863


def person_with_a_helmet():
    """Fake model: in every frame, one person wearing a helmet and no vest.

    The person's box is (8, 8, 16, 16). The helmet is a small box centred at
    (12, 9), so it is inside the person's box, at the top of their head.
    """
    rows = empty_rows(len(LABELS))
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.9, 0.0, 0.0, 0.0]
    rows[0] = [1.5, 1.125, QUARTER_CELL, QUARTER_CELL, 0.9, 0.0, 0.0, 0.9, 0.0]
    return rows


def fake_detector(tmp_path):
    return Detector(make_fake_model(tmp_path / "ppe.onnx", person_with_a_helmet()), LABELS, 0.5)


def read_event_labels(folder):
    return sorted(alert["label"] for alert in read_alerts(folder))


def test_finds_the_zone_under_the_persons_feet():
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    zones = [{"name": "Rollers", "points": [[0, 0.8], [0.5, 0.8], [0.5, 1], [0, 1]]}]

    feet_inside = find_zone_problems((40, 10, 60, 90), frame, zones)  # feet at (0.25, 0.9)
    feet_outside = find_zone_problems((40, 10, 60, 70), frame, zones)  # feet at (0.25, 0.7)

    assert feet_inside == {"in restricted area: Rollers"}
    assert feet_outside == set()


PERSON = (100, 200, 140, 300)  # 100 pixels tall
HEAD = Detection("head", 0.9, (110, 200, 130, 220))  # at the top of PERSON


def test_people_too_small_to_see_are_not_judged():
    small_head = Detection("head", 0.9, (12, 10, 18, 14))

    assert worn_by((10, 10, 20, 30), [small_head], min_height=50) is None
    assert worn_by((10, 10, 40, 90), [small_head], min_height=50) == set()


def test_people_whose_head_is_not_seen_are_not_judged():
    # The head is outside the picture or hidden, or it is not a person: the model
    # once took a column of fire for one. Without a head nobody can tell.
    vest = Detection("safety-vest", 0.9, (100, 230, 140, 260))

    assert worn_by(PERSON, [vest], min_height=50) is None


def test_a_helmet_on_the_persons_head_counts():
    helmet = Detection("helmet", 0.9, (110, 200, 130, 215))  # top of their head

    assert worn_by(PERSON, [HEAD, helmet], min_height=50) == {"helmet"}


def test_a_helmet_alone_also_shows_the_head():
    helmet = Detection("helmet", 0.9, (110, 200, 130, 215))

    assert worn_by(PERSON, [helmet], min_height=50) == {"helmet"}


def test_a_helmet_outside_the_persons_box_belongs_to_someone_else():
    helmet = Detection("helmet", 0.9, (300, 200, 320, 215))  # on another person

    assert worn_by(PERSON, [HEAD, helmet], min_height=50) == set()


def test_the_models_safety_vest_counts_as_a_vest():
    vest = Detection("safety-vest", 0.9, (100, 230, 140, 260))

    assert worn_by(PERSON, [HEAD, vest], min_height=50) == {"vest"}


def test_watch_camera_alerts_once_per_problem(tmp_path):
    detector = fake_detector(tmp_path)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({"mixer_1": [{"name": "Rollers", "points": WHOLE_PICTURE}]}))
    event_log = EventLog(str(tmp_path / "events"))
    video = make_video(tmp_path / "mixer.avi", frame_count=30, frame_rate=10)
    camera = {"name": "mixer_1", "area": "Mixing", "source": video}

    watch_camera(camera, SETTINGS, detector, CameraFile(zones_path), event_log)

    # The person wears a helmet but no vest, and stands in the zone for all 6 checks.
    assert read_event_labels(tmp_path / "events") == ["in restricted area: Rollers", "no vest"]


def test_a_camera_in_an_area_with_no_ppe_list_is_not_checked(tmp_path, caplog):
    # The Cameras page stops this, but the camera list can be edited by hand.
    detector = fake_detector(tmp_path)
    event_log = EventLog(str(tmp_path / "events"))
    video = make_video(tmp_path / "press.avi", frame_count=30, frame_rate=10)
    camera = {"name": "press_4", "area": "Curing", "source": video}

    watch_camera(camera, SETTINGS, detector, CameraFile(tmp_path / "z.json"), event_log)

    assert read_alerts(tmp_path / "events") == []
    assert "press_4 is in area Curing, which has no PPE list" in caplog.text


def test_example_settings_pass_the_settings_check():
    with open(PROJECT_FOLDER / "config" / "ppe_check.toml", "rb") as file:
        settings = tomllib.load(file)

    check_settings(settings)
    assert set(settings["rules"]) == set(SETTINGS["rules"])


def changed_settings(change):
    settings = copy.deepcopy(SETTINGS)
    change(settings)
    return settings


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda s: s["model"].update(labels=["head", "helmet", "safety-vest"]), "person"),
        (lambda s: s["areas"].update(Mixing=["goggles"]), "goggles"),
        (lambda s: s["areas"].update(Mixing=["helmet", "shoes"]), "shoes"),
    ],
    ids=["no-person-label", "unknown-ppe", "model-lacks-ppe"],
)
def test_settings_check_stops_bad_settings(change, message):
    with pytest.raises(ValueError, match=message):
        check_settings(changed_settings(change))


def test_program_runs_from_the_command_line(tmp_path):
    model = make_fake_model(tmp_path / "ppe.onnx", person_with_a_helmet())
    video = make_video(tmp_path / "mixer.avi", frame_count=30, frame_rate=10)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({"mixer_1": [{"name": "Rollers", "points": WHOLE_PICTURE}]}))
    cameras = tmp_path / "cameras.json"
    save_cameras(
        cameras,
        [{"name": "mixer_1", "area": "Mixing", "source": video, "checks": ["ppe"]}],
    )
    settings = tmp_path / "settings.toml"
    settings.write_text(
        f"""
[model]
path = '{model}'
labels = ["person", "head", "helmet", "safety-vest"]
min_score = 0.5

[rules]
checks_per_second = 2
min_person_height = 5
zone_window = 3
zone_needed_hits = 2
ppe_window = 4
ppe_needed_hits = 3
track_max_move = 0.6
track_forget_after = 6

[zones]
path = '{zones_path}'

[events]
folder = '{tmp_path / "events"}'

[areas]
Mixing = ["helmet", "vest"]

[cameras]
path = '{cameras}'
"""
    )

    code, output = run_check("safety.ppe_check", settings, "mixer_1")

    assert code == 0, output
    assert "ALERT: no vest on camera mixer_1" in output
    assert read_event_labels(tmp_path / "events") == ["in restricted area: Rollers", "no vest"]
