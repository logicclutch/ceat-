from datetime import time
from pathlib import Path

import pytest

from safety.shifts import Shift
from safety.web_settings import load_web_settings

PROJECT_FOLDER = Path(__file__).parent.parent

FIRE = """
[model]
path = "models/fire_smoke.onnx"
kind = "yolov5"
labels = ["smoke", "fire"]
min_score = 0.5

[rules]
checks_per_second = 2
window = 5
needed_hits = 4
smoke_min_growth = 0.8
cooldown_minutes = 5

[events]
folder = "events"

[cameras]
path = "config/cameras.json"
"""

PPE = """
[model]
labels = ["person", "head", "helmet", "safety-vest"]

[rules]
min_person_height = 120

[zones]
path = "config/zones.json"

[events]
folder = "events"

[areas]
Mixing = ["helmet"]
"Rubber store" = ["helmet", "vest"]

[cameras]
path = "config/cameras.json"
"""

FORKLIFT = """
[model]
labels = ["person", "forklift"]

[rules]
forklift_length = 3.5
forklift_width = 1.2

[floor_maps]
path = "config/floor_maps.json"

[events]
folder = "events"

[cameras]
path = "config/cameras.json"
"""

EXIT = """
[people_model]
labels = ["person", "forklift"]

[rules]
seconds_between_checks = 10
changed_below = 0.5
blocked_part = 0.3
min_visible = 0.5
whole_view_limit = 0.6
window = 60
needed_hits = 54

[exit_zones]
path = "config/exit_zones.json"

[clear_photos]
folder = "config/clear_photos"

[events]
folder = "events"

[cameras]
path = "config/cameras.json"
"""


ALL_CHECKS = ("fire", "ppe", "forklift", "exit")

SHIFTS = """
[[shifts]]
name = "Day"
start = "08:00"

[[shifts]]
name = "Night"
start = "20:00"
"""


def write_settings(
    folder, fire=FIRE, ppe=PPE, forklift=FORKLIFT, exits=EXIT, checks=ALL_CHECKS, shifts=SHIFTS
):
    """Write each check's settings file and a web settings file naming them. Return its path."""
    texts = {"fire": fire, "ppe": ppe, "forklift": forklift, "exit": exits}
    lines = ["[login]", f"users = '{folder / 'users.json'}'", "", "[checks]"]
    for check in checks:
        path = folder / f"{check}.toml"
        path.write_text(texts[check])
        lines.append(f"{check} = '{path}'")
    web = folder / "web.toml"
    web.write_text("\n".join(lines) + "\n" + shifts)
    return str(web)


def test_example_web_settings_load(monkeypatch):
    monkeypatch.chdir(PROJECT_FOLDER)  # the paths in the settings are from the Ceat folder

    settings = load_web_settings("config/web.toml")

    assert settings["events"] == {"folder": "events"}
    assert settings["zones"] == {"path": "config/zones.json"}
    assert settings["floor_maps"] == {"path": "config/floor_maps.json"}
    assert settings["exit_zones"] == {"path": "config/exit_zones.json"}
    assert settings["clear_photos"] == {"folder": "config/clear_photos"}
    assert [shift.name for shift in settings["shifts"]] == ["A", "B", "C"]
    assert settings["cameras"] == {"path": "config/cameras.json"}
    assert settings["ppe_areas"] == ["Mixing", "Curing", "Rubber store", "Warehouse"]


def test_the_camera_list_and_ppe_areas_are_read(tmp_path):
    settings = load_web_settings(write_settings(tmp_path))

    assert settings["cameras"] == {"path": "config/cameras.json"}
    assert settings["ppe_areas"] == ["Mixing", "Rubber store"]


def test_the_fire_model_and_rules_are_read_for_the_replays(tmp_path):
    settings = load_web_settings(write_settings(tmp_path))

    assert settings["fire"]["model"]["path"] == "models/fire_smoke.onnx"
    assert settings["fire"]["rules"]["needed_hits"] == 4
    assert settings["replays"] == {"folder": "events/replays"}


def test_the_ppe_model_is_read_for_the_replays(tmp_path):
    settings = load_web_settings(write_settings(tmp_path))

    assert settings["ppe"]["model"]["labels"] == ["person", "head", "helmet", "safety-vest"]
    assert settings["ppe"]["areas"]["Rubber store"] == ["helmet", "vest"]
    assert settings["ppe"]["rules"]["min_person_height"] == 120


def test_the_forklift_model_is_read_for_the_replays(tmp_path):
    settings = load_web_settings(write_settings(tmp_path))

    assert settings["forklift"]["model"]["labels"] == ["person", "forklift"]


def test_the_exit_people_model_and_rules_are_read_for_the_exit_page(tmp_path):
    settings = load_web_settings(write_settings(tmp_path))

    assert settings["exit"]["model"]["labels"] == ["person", "forklift"]
    assert settings["exit"]["rules"]["blocked_part"] == 0.3


def test_the_fire_settings_need_a_model_and_rules(tmp_path):
    fire = FIRE.replace("[rules]", "[old_rules]")

    with pytest.raises(ValueError, match=r"\[rules\]"):
        load_web_settings(write_settings(tmp_path, fire=fire))


def test_every_check_needs_a_settings_file(tmp_path):
    with pytest.raises(ValueError, match="exit"):
        load_web_settings(write_settings(tmp_path, checks=("fire", "ppe", "forklift")))


def test_checks_must_share_one_events_folder(tmp_path):
    fire = FIRE.replace('folder = "events"', 'folder = "fire_events"')

    with pytest.raises(ValueError, match="same events folder"):
        load_web_settings(write_settings(tmp_path, fire=fire))


def test_checks_must_share_one_camera_list(tmp_path):
    fire = FIRE.replace("config/cameras.json", "config/fire_cameras.json")

    with pytest.raises(ValueError, match="same camera list"):
        load_web_settings(write_settings(tmp_path, fire=fire))


def test_bad_check_settings_stop_the_web_page(tmp_path):
    forklift = FORKLIFT.replace('labels = ["person", "forklift"]', 'labels = ["person"]')

    with pytest.raises(ValueError, match="forklift"):
        load_web_settings(write_settings(tmp_path, forklift=forklift))


def test_bad_exit_settings_stop_the_web_page(tmp_path):
    exits = EXIT.replace("blocked_part = 0.3", "blocked_part = 0")

    with pytest.raises(ValueError, match="blocked_part"):
        load_web_settings(write_settings(tmp_path, exits=exits))


def test_shifts_are_read(tmp_path):
    settings = load_web_settings(write_settings(tmp_path))

    assert settings["shifts"] == [Shift("Day", time(8), 12.0), Shift("Night", time(20), 12.0)]


def test_the_web_page_needs_a_shift_timetable(tmp_path):
    with pytest.raises(ValueError, match="shifts"):
        load_web_settings(write_settings(tmp_path, shifts=""))
