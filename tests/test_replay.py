import json

import cv2
import numpy as np
import pytest

from safety.detector import Detector
from safety.replay import (
    find_alerts,
    find_boxes,
    make_replay,
    make_video,
    replay_folder,
)
from tests.helpers import LABELS, empty_rows, make_fake_model, make_video as write_grey_video
from tests.helpers import write_video

RULES = {
    "checks_per_second": 2,
    "window": 5,
    "needed_hits": 4,
    "smoke_min_growth": 0.8,
    "cooldown_minutes": 5,
}


def smoke_detector(tmp_path) -> Detector:
    """A detector that sees smoke in the middle of every frame."""
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]
    return Detector(make_fake_model(tmp_path / "model.onnx", rows), LABELS, min_score=0.5)


def smoke_look(time: float) -> dict:
    return {"time": time, "boxes": [{"label": "smoke", "score": 0.9, "box": [10, 10, 20, 20]}]}


def frame_count(path) -> int:
    video = cv2.VideoCapture(str(path))
    count = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    video.release()
    return count


def test_replay_folder_is_new_for_a_new_video(tmp_path):
    video = tmp_path / "mixer.avi"
    video.write_bytes(b"first")
    camera = {"name": "mixer_1", "source": str(video)}
    first = replay_folder(tmp_path / "replays", camera)

    video.write_bytes(b"second video")

    second = replay_folder(tmp_path / "replays", camera)
    assert first != second
    assert first.parent == second.parent == tmp_path / "replays" / "mixer_1"
    assert replay_folder(tmp_path / "replays", camera) == second


def test_replay_folder_stays_inside_the_replays_folder_for_any_name(tmp_path):
    video = tmp_path / "mixer.avi"
    video.write_bytes(b"video")

    folder = replay_folder(tmp_path / "replays", {"name": "../Mixer 1", "source": str(video)})

    assert folder.parent.parent == tmp_path / "replays"


def test_make_video_copies_every_frame_to_mp4(tmp_path):
    source = write_grey_video(tmp_path / "mixer.avi", frame_count=20, frame_rate=10)

    make_video(source, tmp_path / "video.mp4")

    assert (tmp_path / "video.mp4").read_bytes()[4:8] == b"ftyp"
    assert frame_count(tmp_path / "video.mp4") == 20
    assert list(tmp_path.glob("unfinished*")) == []


def test_make_video_makes_the_size_even(tmp_path):
    # The browser video format needs an even width and height.
    frames = [np.full((49, 65, 3), 100, dtype=np.uint8)] * 5
    source = write_video(tmp_path / "odd.avi", frames, frame_rate=5)

    make_video(source, tmp_path / "video.mp4")

    video = cv2.VideoCapture(str(tmp_path / "video.mp4"))
    size = (video.get(cv2.CAP_PROP_FRAME_WIDTH), video.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video.release()
    assert size == (64, 48)


def test_make_video_explains_a_broken_file(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_text("not a video")

    with pytest.raises(RuntimeError, match="Could not copy the video"):
        make_video(str(broken), tmp_path / "video.mp4")
    assert not (tmp_path / "video.mp4").exists()


def test_find_boxes_looks_five_times_a_second(tmp_path):
    video = write_grey_video(tmp_path / "mixer.avi", frame_count=30, frame_rate=10)
    progress = []

    found = find_boxes(video, smoke_detector(tmp_path), lambda done, total: progress.append(done))

    assert (found["width"], found["height"], found["seconds"]) == (64, 48, 3.0)
    assert [look["time"] for look in found["looks"]] == [n / 5 for n in range(15)]
    first_box = found["looks"][0]["boxes"][0]
    assert first_box["label"] == "smoke"
    assert first_box["score"] == 0.81  # "something is here" 0.9 x "it is smoke" 0.9
    assert len(first_box["box"]) == 4
    assert progress[-1] == 30


def test_find_alerts_follows_the_check_rules():
    looks = [smoke_look(n / 5) for n in range(20)]

    # Checks at 0, 0.6, 1.0 and 1.6 seconds. The 4th check alerts.
    # The cooldown stops a second alert.
    assert find_alerts(looks, RULES) == [{"label": "smoke", "time": 1.6}]


def test_find_alerts_needs_enough_sightings():
    looks = [smoke_look(0.0), {"time": 0.6, "boxes": []}, smoke_look(1.0), smoke_look(1.6)]

    assert find_alerts(looks, RULES) == []


def test_make_replay_makes_the_video_and_the_fire_boxes(tmp_path):
    video = write_grey_video(tmp_path / "mixer.avi", frame_count=30, frame_rate=10)
    camera = {"name": "mixer_1", "source": video, "checks": ["fire", "ppe"]}

    make_replay(camera, tmp_path / "replay", {"fire": smoke_detector(tmp_path)}, RULES)

    assert frame_count(tmp_path / "replay" / "video.mp4") == 30
    boxes = json.loads((tmp_path / "replay" / "fire.json").read_text())
    assert len(boxes["looks"]) == 15
    assert boxes["alerts"] == [{"label": "smoke", "time": 1.6}]
    # The page explains the rule next to the charts.
    assert boxes["rules"] == RULES
    assert boxes["min_score"] == 0.5


def test_make_replay_without_the_fire_check_makes_only_the_video(tmp_path):
    video = write_grey_video(tmp_path / "dock.avi", frame_count=10, frame_rate=10)
    camera = {"name": "dock_1", "source": video, "checks": ["forklift"]}

    make_replay(camera, tmp_path / "replay", {"fire": smoke_detector(tmp_path)}, RULES)

    assert sorted(path.name for path in (tmp_path / "replay").iterdir()) == ["video.mp4"]


def test_make_replay_saves_the_ppe_boxes_without_fire_rules(tmp_path):
    video = write_grey_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10)
    camera = {"name": "mixer_1", "source": video, "checks": ["ppe"]}
    detectors = {"fire": smoke_detector(tmp_path), "ppe": smoke_detector(tmp_path)}

    make_replay(camera, tmp_path / "replay", detectors, RULES)

    assert not (tmp_path / "replay" / "fire.json").exists()  # not a fire camera
    boxes = json.loads((tmp_path / "replay" / "ppe.json").read_text())
    assert len(boxes["looks"]) == 5
    assert boxes["min_score"] == 0.5
    assert "alerts" not in boxes and "rules" not in boxes


def test_find_boxes_refuses_a_video_it_cannot_read(tmp_path):
    broken = tmp_path / "video.mp4"
    broken.write_bytes(b"not a video")

    with pytest.raises(RuntimeError, match="Could not read any frames from the video."):
        find_boxes(str(broken), smoke_detector(tmp_path))


def test_make_replay_saves_no_empty_boxes(tmp_path):
    folder = tmp_path / "replay"
    folder.mkdir()
    (folder / "video.mp4").write_bytes(b"not a video")  # e.g. half written by someone else
    camera = {"name": "mixer_1", "source": str(tmp_path / "x.avi"), "checks": ["fire"]}

    with pytest.raises(RuntimeError):
        make_replay(camera, folder, {"fire": smoke_detector(tmp_path)}, RULES)

    assert not (folder / "fire.json").exists()


def test_make_video_leaves_another_programs_unfinished_file_alone(tmp_path):
    source = write_grey_video(tmp_path / "mixer.avi", frame_count=10, frame_rate=10)
    target = tmp_path / "replay" / "video.mp4"
    target.parent.mkdir()
    other = target.with_name("unfinished-1.mp4")  # another program, still writing
    other.write_bytes(b"half a video")

    make_video(str(source), target)

    assert other.read_bytes() == b"half a video"
    assert frame_count(target) == 10
