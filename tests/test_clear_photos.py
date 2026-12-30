from datetime import datetime, timedelta

import numpy as np

from safety.clear_photos import clear_photo_path, read_clear_photo, save_clear_photo, taken_at


def test_the_file_name_is_made_safe(tmp_path):
    assert clear_photo_path(tmp_path, "dock_1") == tmp_path / "dock_1.jpg"
    assert clear_photo_path(tmp_path, "Dock 1/../x").parent == tmp_path


def test_names_that_differ_only_in_capitals_get_different_photos(tmp_path):
    upper = clear_photo_path(tmp_path, "Dock 1").name
    lower = clear_photo_path(tmp_path, "dock 1").name
    assert upper.lower() != lower.lower()


def test_a_saved_photo_reads_back_at_the_size_asked_for(tmp_path):
    path = clear_photo_path(tmp_path / "clear_photos", "dock_1")
    save_clear_photo(path, np.full((48, 64, 3), 100, dtype=np.uint8))

    photo = read_clear_photo(path, (24, 32, 3))

    assert photo.shape == (24, 32, 3)
    assert abs(int(photo[0, 0, 0]) - 100) <= 2  # JPEG changes values a little
    assert not path.with_suffix(".tmp").exists()


def test_no_photo_yet(tmp_path):
    path = clear_photo_path(tmp_path, "dock_1")

    assert read_clear_photo(path, (24, 32, 3)) is None
    assert taken_at(path) is None


def test_a_broken_photo_reads_as_none(tmp_path):
    path = clear_photo_path(tmp_path, "dock_1")
    path.write_bytes(b"not a picture")

    assert read_clear_photo(path, (24, 32, 3)) is None


def test_taken_at_is_when_the_photo_was_saved(tmp_path):
    path = clear_photo_path(tmp_path, "dock_1")
    save_clear_photo(path, np.zeros((48, 64, 3), dtype=np.uint8))

    assert abs(taken_at(path) - datetime.now()) < timedelta(seconds=5)
