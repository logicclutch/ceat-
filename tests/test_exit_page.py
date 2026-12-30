import numpy as np

from safety.clear_photos import clear_photo_path, save_clear_photo
from safety.detector import Detection
from safety.exit_page import NEEDS_SETUP, find_exit_looks
from tests.helpers import floor_picture, write_video

HEIGHT, WIDTH = 120, 160
RULES = {
    "picture_width": 160,
    "changed_below": 0.5,
    "blocked_part": 0.3,
    "min_visible": 0.5,
    "whole_view_limit": 0.6,
}
# The middle of the picture: x from 40 to 120, y from 30 to 90.
EXIT_ZONE = {"name": "Exit 1", "points": [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]}


def floor():
    return floor_picture(HEIGHT, WIDTH)


def with_pallet():
    picture = floor()
    picture[40:80, 50:110] = 70  # covers half the exit zone
    return picture


class People:
    """Stands in for the model: finds the same people in every picture."""

    def __init__(self, boxes=()):
        self.boxes = list(boxes)

    def detect(self, frame):
        return [Detection("person", 0.9, box) for box in self.boxes]


def looks_for(tmp_path, frames, detector=None, zones=(EXIT_ZONE,), has_clear_photo=True):
    photo = clear_photo_path(tmp_path / "clear_photos", "dock_1")
    if has_clear_photo:
        save_clear_photo(photo, floor())
    video = write_video(tmp_path / "dock.avi", frames, frame_rate=10)
    return find_exit_looks(video, list(zones), photo, detector or People(), RULES, 10)


def test_a_pallet_in_the_exit_zone_shows_it_blocked(tmp_path):
    found = looks_for(tmp_path, [floor(), with_pallet()])

    clear, blocked = (look["zones"][0] for look in found["looks"])
    assert clear["blocked"] is False
    assert clear["part"] < 0.1
    assert blocked["blocked"] is True
    assert blocked["part"] >= 0.3
    assert blocked["name"] == "Exit 1"
    assert blocked["points"] == EXIT_ZONE["points"]


def test_the_looks_have_their_time_and_the_picture_size(tmp_path):
    found = looks_for(tmp_path, [floor(), floor(), floor()])

    assert [look["time"] for look in found["looks"]] == [0.0, 0.1, 0.2]
    assert (found["width"], found["height"]) == (WIDTH, HEIGHT)


def test_people_are_shown_and_a_hidden_zone_is_not_judged(tmp_path):
    person = (30, 20, 130, 100)  # hides nearly all of the exit zone

    found = looks_for(tmp_path, [with_pallet()], People([person]))

    look = found["looks"][0]
    assert look["boxes"] == [{"label": "person", "score": 0.9, "box": [30, 20, 130, 100]}]
    assert look["zones"][0]["part"] is None
    assert look["zones"][0]["blocked"] is False


def test_lights_going_off_is_shown_as_a_changed_view_not_a_block(tmp_path):
    dark = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)

    look = looks_for(tmp_path, [dark])["looks"][0]

    assert look["view_changed"] is True
    assert look["zones"][0]["blocked"] is False


def test_a_camera_without_a_clear_photo_or_zones_says_what_to_do(tmp_path):
    no_photo = looks_for(tmp_path, [floor()], has_clear_photo=False)
    no_zones = looks_for(tmp_path, [floor()], zones=())

    assert no_photo == {"looks": [], "problem": NEEDS_SETUP}
    assert no_zones == {"looks": [], "problem": NEEDS_SETUP}
