import threading
import tomllib
from pathlib import Path

from safety.detector import Detector
from safety.camera_list import save_cameras
from safety.events import EventLog
from safety.fire_check import watch_camera
from tests.helpers import (
    LABELS,
    empty_rows,
    make_fake_model,
    make_video,
    read_alerts,
    run_check,
)

PROJECT_FOLDER = Path(__file__).parent.parent

RULES = {
    "checks_per_second": 2,
    "window": 5,
    "needed_hits": 4,
    "smoke_min_growth": 0.8,
    "cooldown_minutes": 5,
}


def smoke_in_every_frame():
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]
    return rows


def test_watch_camera_alerts_once_for_smoke_that_stays(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", smoke_in_every_frame())
    detector = Detector(model_path, LABELS, min_score=0.5)
    event_log = EventLog(str(tmp_path / "events"))
    video = make_video(tmp_path / "mixer.avi", frame_count=30, frame_rate=10)
    camera = {"name": "mixer_1", "area": "Mixing", "source": video}

    watch_camera(camera, RULES, detector, event_log)

    # 6 checks: the alert comes on check 4, and the cooldown stops repeats.
    events = read_alerts(tmp_path / "events")
    assert [(event["camera"], event["label"]) for event in events] == [("mixer_1", "smoke")]


def test_a_looped_camera_keeps_alerting_until_stopped(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", smoke_in_every_frame())
    detector = Detector(model_path, LABELS, min_score=0.5)
    event_log = EventLog(str(tmp_path / "events"))
    # 1 second of video at 20 frames a second, checked 2 times a second.
    video = make_video(tmp_path / "mixer.avi", frame_count=20, frame_rate=20)
    camera = {"name": "mixer_1", "area": "Mixing", "source": video}
    rules = {**RULES, "cooldown_minutes": 0.0}
    stop = threading.Event()
    threading.Timer(3.5, stop.set).start()

    watch_camera(camera, rules, detector, event_log, stop, loop=True)

    # About 7 checks in 3.5 s, though the video has only 2: it went round
    # again. The alert comes on check 4, then again on every check after it.
    assert len(read_alerts(tmp_path / "events")) >= 2


def test_program_runs_from_the_command_line(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", smoke_in_every_frame())
    video = make_video(tmp_path / "mixer.avi", frame_count=30, frame_rate=10)
    cameras = tmp_path / "cameras.json"
    save_cameras(
        cameras,
        [{"name": "mixer_1", "area": "Mixing", "source": video, "checks": ["fire"]}],
    )
    settings = tmp_path / "settings.toml"
    settings.write_text(
        f"""
[model]
path = '{model_path}'
labels = ["fire", "smoke", "steam"]
min_score = 0.5

[rules]
checks_per_second = 2
window = 5
needed_hits = 4
smoke_min_growth = 0.8
cooldown_minutes = 5

[events]
folder = '{tmp_path / "events"}'

[cameras]
path = '{cameras}'
"""
    )

    code, output = run_check("safety.fire_check", settings, "mixer_1")

    assert code == 0, output
    assert "ALERT: smoke on camera mixer_1" in output
    assert len(read_alerts(tmp_path / "events")) == 1


def test_example_settings_file_has_every_setting():
    with open(PROJECT_FOLDER / "config" / "fire_check.toml", "rb") as file:
        settings = tomllib.load(file)

    assert set(settings["model"]) == {"path", "kind", "labels", "min_score"}
    assert set(settings["rules"]) == set(RULES)
    assert set(settings["events"]) == {"folder"}
    assert settings["cameras"] == {"path": "config/cameras.json", "loop_videos": True}
