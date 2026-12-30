import pytest

from safety import replay_keeper
from safety.camera_list import CameraList, save_cameras
from safety.check_models import CheckModels
from safety.replay_keeper import ReplayKeeper
from tests.helpers import LABELS, empty_rows, make_fake_model, make_video

RULES = {
    "checks_per_second": 2,
    "window": 5,
    "needed_hits": 4,
    "smoke_min_growth": 0.8,
    "cooldown_minutes": 5,
}
PPE_LABELS = ["person", "head", "helmet", "safety-vest"]


@pytest.fixture
def setup(tmp_path):
    """A keeper with no cameras yet. Returns (keeper, save) where save sets the camera list."""
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]
    model = {"path": make_fake_model(tmp_path / "model.onnx", rows), "labels": LABELS,
             "min_score": 0.5}
    cameras = tmp_path / "cameras.json"
    save_cameras(cameras, [])
    keeper = ReplayKeeper(tmp_path / "replays", CameraList(cameras), {"fire": model}, RULES)

    def save(camera_list):
        save_cameras(cameras, camera_list)

    return keeper, save


def camera(source, checks=("fire",), name="mixer_1"):
    return {"name": name, "area": "Mixing", "source": str(source), "checks": list(checks)}


def test_makes_a_replay_with_boxes_for_a_fire_camera(setup, tmp_path):
    keeper, save = setup
    save([camera(make_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10))])

    keeper.update()

    folder = keeper.ready_folder("mixer_1")
    # The version is the folder name, so a changed video gets a new web address
    # and the browser cannot mix it up with the old one it kept.
    assert keeper.state("mixer_1") == {"state": "ready", "boxes": ["fire"], "version": folder.name}
    assert sorted(path.name for path in folder.iterdir()) == ["fire.json", "video.mp4"]


def test_a_ppe_camera_gets_ppe_boxes_too(tmp_path):
    rows = empty_rows(len(PPE_LABELS))
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.9, 0.0, 0.0, 0.0]  # a person in every frame
    ppe_model = {"path": make_fake_model(tmp_path / "ppe.onnx", rows), "labels": PPE_LABELS,
                 "min_score": 0.5}
    cameras = tmp_path / "cameras.json"
    video = make_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10)
    save_cameras(cameras, [camera(video, ["fire", "ppe"])])
    keeper = ReplayKeeper(tmp_path / "replays", CameraList(cameras), {"ppe": ppe_model}, RULES)

    keeper.update()

    folder = keeper.ready_folder("mixer_1")
    assert keeper.state("mixer_1")["boxes"] == ["ppe"]
    assert sorted(path.name for path in folder.iterdir()) == ["ppe.json", "video.mp4"]


def test_makes_only_the_video_for_other_checks(setup, tmp_path):
    keeper, save = setup
    save([camera(make_video(tmp_path / "dock.avi", frame_count=10, frame_rate=10), ["exit"])])

    keeper.update()

    assert keeper.state("mixer_1")["boxes"] == []


def test_live_cameras_get_no_replay(setup):
    keeper, save = setup
    save([camera("rtsp://10.0.0.5/live")])

    keeper.update()

    assert keeper.ready_folder("mixer_1") is None
    assert not (keeper.root / "mixer_1").exists()


def test_a_missing_file_is_explained(setup, tmp_path):
    keeper, save = setup
    save([camera(tmp_path / "missing.mp4")])

    keeper.update()

    assert keeper.state("mixer_1") == {"state": "failed", "text": "The video file is missing."}


def test_a_broken_video_is_tried_only_once(setup, tmp_path, monkeypatch):
    keeper, save = setup
    broken = tmp_path / "broken.mp4"
    broken.write_text("not a video")
    save([camera(broken)])
    tries = []
    real_make_replay = replay_keeper.make_replay

    def counted_make_replay(*args, **kwargs):
        tries.append(1)
        return real_make_replay(*args, **kwargs)

    monkeypatch.setattr(replay_keeper, "make_replay", counted_make_replay)

    keeper.update()
    keeper.update()

    assert keeper.state("mixer_1")["state"] == "failed"
    assert keeper.state("mixer_1")["text"].startswith("Could not copy the video")
    assert len(tries) == 1


def test_a_changed_video_gets_a_new_replay(setup, tmp_path):
    keeper, save = setup
    video = tmp_path / "mixer.avi"
    save([camera(make_video(video, frame_count=10, frame_rate=10))])
    keeper.update()
    old_folder = keeper.ready_folder("mixer_1")

    make_video(video, frame_count=20, frame_rate=10)
    keeper.update()

    new_folder = keeper.ready_folder("mixer_1")
    assert new_folder != old_folder
    assert not old_folder.exists()
    assert new_folder.exists()


def test_a_removed_camera_loses_its_replay(setup, tmp_path):
    keeper, save = setup
    save([camera(make_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10))])
    keeper.update()

    save([])
    keeper.update()

    assert not (keeper.root / "mixer_1").exists()
    assert keeper.ready_folder("mixer_1") is None
    assert keeper.state("mixer_1") == {"state": "waiting"}


def test_a_camera_with_any_name_keeps_its_replay(setup, tmp_path):
    keeper, save = setup
    video = make_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10)
    save([camera(video, name="Mixer 1 (north)")])

    keeper.update()
    keeper.update()

    assert keeper.ready_folder("Mixer 1 (north)").exists()


def test_without_a_model_the_video_still_plays(setup, tmp_path):
    keeper, save = setup
    keeper.models = CheckModels({"fire": {"path": str(tmp_path / "no_model.onnx"),
                                          "labels": LABELS, "min_score": 0.5}})
    save([camera(make_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10))])

    keeper.update()

    state = keeper.state("mixer_1")
    assert state["state"] == "ready"
    assert state["boxes"] == []
    assert state["problems"]["fire"].startswith("No fire boxes: could not load the fire model")
