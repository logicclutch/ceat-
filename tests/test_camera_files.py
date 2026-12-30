import os

from safety.camera_files import CameraFile, load_lists, save_lists

LEFT_HALF = {"name": "Left half", "points": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}
TRIANGLE = {"name": "Triangle", "points": [[0.6, 0.2], [0.9, 0.2], [0.9, 0.5]]}


def test_missing_file_means_empty_lists(tmp_path):
    assert load_lists(tmp_path / "zones.json") == {}


def test_saved_lists_load_back(tmp_path):
    path = tmp_path / "config" / "zones.json"

    save_lists(path, {"mixer_1": [LEFT_HALF]})

    assert load_lists(path) == {"mixer_1": [LEFT_HALF]}


def test_camera_file_reads_again_after_a_change(tmp_path):
    path = tmp_path / "zones.json"
    save_lists(path, {"mixer_1": [LEFT_HALF]})
    camera_file = CameraFile(path)
    assert camera_file.for_camera("mixer_1") == [LEFT_HALF]

    save_lists(path, {"mixer_1": [TRIANGLE]})
    bump_change_time(path)

    assert camera_file.for_camera("mixer_1") == [TRIANGLE]
    assert camera_file.for_camera("press_4") == []


def test_camera_file_keeps_the_old_lists_if_the_file_is_broken(tmp_path):
    path = tmp_path / "zones.json"
    save_lists(path, {"mixer_1": [LEFT_HALF]})
    camera_file = CameraFile(path)
    camera_file.for_camera("mixer_1")

    path.write_text("{ this is not json")
    bump_change_time(path)

    assert camera_file.for_camera("mixer_1") == [LEFT_HALF]


def bump_change_time(path):
    """Make sure the file looks changed, even on file systems with coarse times."""
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
