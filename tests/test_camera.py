import itertools
import threading
import time

import cv2
import pytest

from safety import camera
from safety.camera import grab_frame, loops_videos, read_frames, read_timed_frames
from tests.helpers import make_video


def frame_numbers(frames):
    """Each test frame has brightness n * 8, so this gives back n."""
    return [round(frame.mean() / 8) for frame in frames]


def test_reads_about_the_asked_number_of_frames_per_second(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=30, frame_rate=10)

    frames = list(read_frames(video, checks_per_second=2))

    # 10 frames a second and 2 checks a second: every 5th frame.
    assert frame_numbers(frames) == [5, 10, 15, 20, 25, 30]


def test_reads_every_frame_when_asked_for_more_than_the_video_has(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=6, frame_rate=10)

    frames = list(read_frames(video, checks_per_second=20))

    assert frame_numbers(frames) == [1, 2, 3, 4, 5, 6]


def test_timed_frames_give_the_time_in_the_video(tmp_path):
    # 20 frames a second and 3 checks a second: every 7th frame, so not exactly 3 a second.
    video = make_video(tmp_path / "test.avi", frame_count=21, frame_rate=20)

    frames = list(read_timed_frames(video, checks_per_second=3))

    assert [seconds for seconds, _ in frames] == pytest.approx([0.35, 0.7, 1.05])
    assert frame_numbers(frame for _, frame in frames) == [7, 14, 21]


def test_missing_video_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        next(read_frames(str(tmp_path / "missing.mp4"), checks_per_second=2))


def test_broken_video_file_raises(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_text("this is not a video")

    with pytest.raises(ValueError, match="Cannot open"):
        next(read_frames(str(broken), checks_per_second=2))


def test_reading_stops_when_asked(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=30, frame_rate=10)
    stop = threading.Event()
    frames = read_frames(video, checks_per_second=2, stop=stop)

    first = next(frames)
    stop.set()

    assert frame_numbers([first]) == [5]
    assert list(frames) == []


def test_a_live_camera_stops_while_waiting_to_reconnect(monkeypatch):
    # A camera that gives no video, like one that is switched off.
    monkeypatch.setattr(camera, "open_video", lambda source: cv2.VideoCapture())
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    started = time.monotonic()

    assert list(read_frames("rtsp://10.0.0.5/live", checks_per_second=2, stop=stop)) == []
    # Without stopping, it would wait the whole RECONNECT_SECONDS (5) first.
    assert time.monotonic() - started < 2


def test_grab_frame_gives_the_first_frame(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=3, frame_rate=10)

    assert frame_numbers([grab_frame(video)]) == [1]


def test_grab_frame_gives_none_when_there_is_no_picture(tmp_path):
    assert grab_frame(str(tmp_path / "missing.mp4")) is None


def test_rtsps_is_a_live_camera():
    assert "rtsps://10.0.0.5/live".startswith(camera.LIVE_PREFIXES)


def test_a_looped_video_starts_again_at_its_end(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=4, frame_rate=20)

    frames = list(itertools.islice(read_timed_frames(video, 20, loop=True), 10))

    assert frame_numbers(frame for _, frame in frames) == [1, 2, 3, 4, 1, 2, 3, 4, 1, 2]
    # The time keeps counting up, one frame (0.05 s) at a time, across each restart.
    assert [seconds for seconds, _ in frames] == pytest.approx([n * 0.05 for n in range(1, 11)])


def test_a_looped_video_plays_at_its_real_speed(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=10, frame_rate=20)
    started = time.monotonic()

    frames = list(itertools.islice(read_frames(video, 20, loop=True), 20))

    # 20 frames at 20 a second is 1 second of video.
    assert len(frames) == 20
    assert time.monotonic() - started >= 0.9


def test_a_looped_video_stops_when_asked(tmp_path):
    video = make_video(tmp_path / "test.avi", frame_count=10, frame_rate=1)
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    started = time.monotonic()

    # The first frame is due after 1 second, but stopping does not wait for it.
    assert list(read_frames(video, 1, stop=stop, loop=True)) == []
    assert time.monotonic() - started < 0.8


def test_a_looped_video_too_short_for_one_check_raises(tmp_path):
    # 3 frames at 10 a second and 1 check a second: no frame is ever checked.
    video = make_video(tmp_path / "test.avi", frame_count=3, frame_rate=10)

    with pytest.raises(ValueError, match="too short"):
        next(read_frames(video, 1, loop=True))


def test_loop_videos_is_read_from_the_camera_settings():
    assert loops_videos({"cameras": {"path": "cameras.json", "loop_videos": True}}) is True
    assert loops_videos({"cameras": {"path": "cameras.json", "loop_videos": False}}) is False
    # Left out: a video file is checked once, as before.
    assert loops_videos({"cameras": {"path": "cameras.json"}}) is False


def test_loop_videos_must_be_true_or_false():
    with pytest.raises(ValueError, match="true or false"):
        loops_videos({"cameras": {"path": "cameras.json", "loop_videos": "yes"}})
