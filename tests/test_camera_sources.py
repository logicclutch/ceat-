from pathlib import Path

import pytest

from safety.camera_sources import camera_for_page, clean_source, hide_password, source_type
from tests.helpers import make_video


@pytest.mark.parametrize(
    ("source", "shown"),
    [
        (
            "rtsp://admin:secret@192.168.1.10:554/stream1",
            "rtsp://admin:****@192.168.1.10:554/stream1",
        ),
        # A password with @ or / in it is still hidden completely.
        ("rtsp://admin:p@ss@10.0.0.5/live", "rtsp://admin:****@10.0.0.5/live"),
        ("rtsp://admin:pa/ss@10.0.0.5/live", "rtsp://admin:****@10.0.0.5/live"),
        ("RTSPS://admin:secret@10.0.0.5/live", "RTSPS://admin:****@10.0.0.5/live"),
        # Nothing to hide.
        ("rtsp://admin@10.0.0.5/live", "rtsp://admin@10.0.0.5/live"),
        ("rtsp://10.0.0.5:554/live", "rtsp://10.0.0.5:554/live"),
        ("/Users/ibm/Desktop/mixer.mp4", "/Users/ibm/Desktop/mixer.mp4"),
    ],
)
def test_hide_password(source, shown):
    assert hide_password(source) == shown


def test_source_type():
    assert source_type("rtsp://10.0.0.5/live") == "rtsp"
    assert source_type("rtsps://10.0.0.5/live") == "rtsp"
    assert source_type("videos/mixer_1.mp4") == "file"


def test_camera_for_page_hides_the_password():
    camera = {
        "name": "mixer_1",
        "area": "Mixing",
        "source": "rtsp://admin:secret@10.0.0.5/live",
        "checks": ["fire"],
    }

    assert camera_for_page(camera) == {
        "name": "mixer_1",
        "area": "Mixing",
        "type": "rtsp",
        "source": "rtsp://admin:****@10.0.0.5/live",
        "checks": ["fire"],
    }


def test_an_rtsp_address_is_kept_without_outside_spaces():
    source = clean_source("rtsp", "  rtsp://admin:secret@10.0.0.5:554/live \n")

    assert source == "rtsp://admin:secret@10.0.0.5:554/live"


@pytest.mark.parametrize(
    "source", ["10.0.0.5/live", "http://10.0.0.5/live", "rtsp://admin:se cret@10.0.0.5/live"]
)
def test_a_wrong_rtsp_address_is_refused_without_showing_it(source):
    with pytest.raises(ValueError, match="rtsp://") as error:
        clean_source("rtsp", source)

    assert source not in str(error.value)


def test_a_video_file_is_kept_as_a_full_path(tmp_path, monkeypatch):
    make_video(tmp_path / "mixer.avi", frame_count=3, frame_rate=10)
    monkeypatch.chdir(tmp_path)

    assert clean_source("file", "mixer.avi") == str(tmp_path.resolve() / "mixer.avi")


def test_quotes_and_home_folder_are_understood(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    make_video(tmp_path / "mixer.avi", frame_count=3, frame_rate=10)

    assert clean_source("file", "'~/mixer.avi'") == str(tmp_path.resolve() / "mixer.avi")


def test_a_missing_video_file_is_refused(tmp_path):
    with pytest.raises(ValueError, match="No video file"):
        clean_source("file", str(tmp_path / "missing.mp4"))


def test_a_folder_is_not_a_video_file(tmp_path):
    (tmp_path / "clips.mp4").mkdir()

    with pytest.raises(ValueError, match="No video file"):
        clean_source("file", str(tmp_path / "clips.mp4"))


def test_a_file_that_is_not_a_video_type_is_refused(tmp_path):
    notes = Path(tmp_path / "notes.txt")
    notes.write_text("hello")

    with pytest.raises(ValueError, match="MP4"):
        clean_source("file", str(notes))
