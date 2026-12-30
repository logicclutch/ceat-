import time

import pytest

from safety import live_view
from safety.live_view import LiveViews
from tests.helpers import LABELS, empty_rows, make_fake_model, make_video

RULES = {
    "checks_per_second": 2,
    "window": 5,
    "needed_hits": 4,
    "smoke_min_growth": 0.8,
    "cooldown_minutes": 5,
}


@pytest.fixture
def live(tmp_path):
    """Live views with a fire model that sees smoke in every picture.

    A looping video file stands in for a live camera: it never ends either.
    """
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]
    model = {"path": make_fake_model(tmp_path / "model.onnx", rows), "labels": LABELS,
             "min_score": 0.5}
    views = LiveViews({"fire": model}, RULES)
    yield views
    views.stop_all()


def camera(source, checks=("fire",), name="gate_1"):
    return {"name": name, "area": "Mixing", "source": str(source), "checks": list(checks)}


def wait_until_live(views, camera, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        shown = views.newest(camera)
        if shown["state"] != "connecting":
            return shown
        time.sleep(0.1)
    raise AssertionError("The camera never showed a picture.")


def test_a_camera_is_connecting_until_its_first_picture(live, tmp_path):
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)

    assert live.newest(camera(video)) == {"state": "connecting"}


def test_shows_the_newest_picture_with_the_fire_boxes(live, tmp_path):
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)

    shown = wait_until_live(live, camera(video))

    assert shown["state"] == "live"
    assert shown["picture"].startswith("data:image/jpeg;base64,")
    found = shown["found"]["fire"]
    assert (found["width"], found["height"]) == (64, 48)
    assert found["rules"] == RULES
    assert found["looks"][0]["time"] == 0
    assert found["looks"][-1]["boxes"][0]["label"] == "smoke"
    assert found["seconds"] >= found["looks"][-1]["time"]
    assert found["alerts"] == []  # one look is not enough for the rule


def test_the_cards_cover_only_the_last_minute(live, tmp_path, monkeypatch):
    monkeypatch.setattr(live_view, "HISTORY_SECONDS", 1.2)
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)
    wait_until_live(live, camera(video))

    time.sleep(3)
    looks = live.newest(camera(video))["found"]["fire"]["looks"]

    assert looks[0]["time"] == 0
    assert looks[-1]["time"] <= 1.2


def test_a_camera_without_the_fire_check_has_no_boxes(live, tmp_path):
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)

    shown = wait_until_live(live, camera(video, checks=["ppe"]))

    assert shown["state"] == "live"
    assert "found" not in shown


def test_a_fire_and_ppe_camera_shows_the_boxes_of_both_models(tmp_path):
    fire_rows = empty_rows()
    fire_rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]  # smoke
    ppe_labels = ["person", "head", "helmet", "safety-vest"]
    ppe_rows = empty_rows(len(ppe_labels))
    ppe_rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.9, 0.0, 0.0, 0.0]  # a person
    models = {
        "fire": {"path": make_fake_model(tmp_path / "fire.onnx", fire_rows), "labels": LABELS,
                 "min_score": 0.5},
        "ppe": {"path": make_fake_model(tmp_path / "ppe.onnx", ppe_rows), "labels": ppe_labels,
                "min_score": 0.5},
    }
    views = LiveViews(models, RULES)
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)
    try:
        shown = wait_until_live(views, camera(video, checks=["fire", "ppe"]))
    finally:
        views.stop_all()

    fire, ppe = shown["found"]["fire"], shown["found"]["ppe"]
    # Each check page draws only its own model's boxes.
    assert [box["label"] for box in fire["looks"][-1]["boxes"]] == ["smoke"]
    assert [box["label"] for box in ppe["looks"][-1]["boxes"]] == ["person"]
    assert "alerts" not in ppe  # the fire cards are only on the fire page


def test_a_missing_video_is_explained(live, tmp_path):
    shown = wait_until_live(live, camera(tmp_path / "missing.mp4"))

    assert shown["state"] == "failed"
    assert "missing.mp4" in shown["text"]


def test_a_reader_stops_when_nobody_watches(live, tmp_path, monkeypatch):
    monkeypatch.setattr(live_view, "STOP_AFTER_SECONDS", 0.5)
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)
    wait_until_live(live, camera(video))
    reader = live.readers["gate_1"]

    time.sleep(2)

    assert reader.stop.is_set()


def test_a_changed_camera_gets_a_new_reader(live, tmp_path):
    first = make_video(tmp_path / "first.avi", frame_count=20, frame_rate=10)
    second = make_video(tmp_path / "second.avi", frame_count=20, frame_rate=10)
    wait_until_live(live, camera(first))
    old = live.readers["gate_1"]

    assert live.newest(camera(second)) == {"state": "connecting"}
    assert old.stop.is_set()
    assert live.readers["gate_1"] is not old


def test_a_model_that_cannot_load_is_explained(tmp_path):
    model = {"path": str(tmp_path / "missing.onnx"), "labels": LABELS, "min_score": 0.5}
    views = LiveViews({"fire": model}, RULES)
    video = make_video(tmp_path / "gate.avi", frame_count=20, frame_rate=10)
    try:
        shown = wait_until_live(views, camera(video))
    finally:
        views.stop_all()

    assert shown["state"] == "live"
    assert "found" not in shown
    assert shown["problems"]["fire"].startswith("No fire boxes: could not load the fire model.")
