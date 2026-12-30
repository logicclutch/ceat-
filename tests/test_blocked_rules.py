import cv2
import numpy as np
import pytest

from safety.blocked_rules import (
    ZoneRules,
    changed_part,
    changed_spots,
    people_mask,
    ssim_map,
    whole_view_changed,
    zone_mask,
)
from tests.helpers import floor_picture

HEIGHT, WIDTH = 120, 160
SHAPE = (HEIGHT, WIDTH)


def floor():
    return floor_picture(HEIGHT, WIDTH)


def with_box(picture, left, top, right, bottom, brightness=70):
    """A plain box with no pattern on it, the hardest kind for SSIM."""
    changed = picture.copy()
    changed[top:bottom, left:right] = brightness
    return changed


def mask(left, top, right, bottom):
    result = np.zeros(SHAPE, dtype=bool)
    result[top:bottom, left:right] = True
    return result


# SSIM


def test_ssim_is_1_for_the_same_picture():
    grey = cv2.cvtColor(floor(), cv2.COLOR_BGR2GRAY)

    assert ssim_map(grey, grey) == pytest.approx(np.ones(SHAPE))


def test_ssim_drops_where_something_new_is():
    clear = cv2.cvtColor(floor(), cv2.COLOR_BGR2GRAY)
    stripes = np.zeros(SHAPE, dtype=np.uint8)
    stripes[:, ::8] = 255  # a strong pattern, like the slats of a pallet

    assert ssim_map(clear, stripes).mean() < 0.5


# Changed spots


def test_nothing_changed_in_the_same_picture():
    assert not changed_spots(floor(), floor(), changed_below=0.5).any()


def test_the_inside_of_a_plain_box_counts_as_changed():
    # SSIM alone only scores the box's outline. The inside is filled in.
    now = with_box(floor(), 50, 30, 110, 90)

    changed = changed_spots(floor(), now, changed_below=0.5)

    assert changed[30:90, 50:110].mean() == 1.0
    assert not changed[:, :40].any()


@pytest.mark.parametrize(
    "light",
    [lambda grey: grey * 0.7, lambda grey: grey + 30],
    ids=["30-percent-darker", "brighter"],
)
def test_a_light_change_is_not_a_change(light):
    lit = np.clip(light(floor().astype(np.float64)), 0, 255).astype(np.uint8)

    assert not changed_spots(floor(), lit, changed_below=0.5).any()


# Masks


def test_zone_mask_fills_the_shape():
    left_half = [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]

    zone = zone_mask(SHAPE, left_half)

    assert zone[:, :80].all()
    assert not zone[:, 81:].any()


def test_people_mask_covers_each_box_and_a_small_margin():
    # SSIM looks at an 11 x 11 window, so a person changes the score
    # up to 5 pixels outside their box too.
    hidden = people_mask(SHAPE, [(10, 20, 30, 60), (150, 100, 170, 130)])

    assert hidden.sum() == 30 * 50 + 15 * 25  # a box past the picture's edge is cut off
    assert hidden[15:65, 5:35].all()
    assert hidden[95:, 145:].all()


# How much of a zone changed


def test_changed_part_of_a_zone():
    zone = mask(0, 0, 100, 100)
    changed = mask(0, 0, 50, 100)
    nobody = np.zeros(SHAPE, dtype=bool)

    assert changed_part(changed, zone, nobody, min_visible=0.5) == pytest.approx(0.5)


def test_changes_hidden_by_people_do_not_count():
    zone = mask(0, 0, 100, 100)
    changed = mask(0, 0, 40, 100)  # a person standing here
    person = mask(0, 0, 40, 100)

    assert changed_part(changed, zone, person, min_visible=0.5) == 0.0


def test_no_answer_when_people_hide_too_much_of_the_zone():
    zone = mask(0, 0, 100, 100)
    nothing_changed = np.zeros(SHAPE, dtype=bool)
    crowd = mask(0, 0, 60, 100)

    assert changed_part(nothing_changed, zone, crowd, min_visible=0.5) is None


def test_no_answer_for_a_zone_with_no_pixels():
    empty = np.zeros(SHAPE, dtype=bool)

    assert changed_part(empty, empty, empty, min_visible=0.5) is None


def test_the_whole_view_changed_when_most_visible_spots_changed():
    nobody = np.zeros(SHAPE, dtype=bool)

    assert whole_view_changed(mask(0, 0, 130, 120), nobody, limit=0.6)
    assert not whole_view_changed(mask(0, 0, 80, 120), nobody, limit=0.6)


def test_people_do_not_count_toward_a_whole_view_change():
    person = mask(0, 0, 80, 120)

    assert not whole_view_changed(mask(0, 0, 100, 120), person, limit=0.6)
    assert not whole_view_changed(mask(0, 0, 160, 120), mask(0, 0, 160, 120), limit=0.6)


# Zone rules

BLOCKED = 0.5  # half the zone changed
CLEAR = 0.0


def test_a_zone_blocked_long_enough_alerts_once():
    rules = ZoneRules(window=4, needed_hits=3, blocked_part=0.3)

    alerts = [rules.check({"Exit 1": part}) for part in [BLOCKED, CLEAR, BLOCKED, BLOCKED, BLOCKED]]

    assert alerts == [[], [], [], ["Exit 1"], []]


def test_a_short_block_does_not_alert():
    rules = ZoneRules(window=4, needed_hits=3, blocked_part=0.3)

    alerts = [rules.check({"Exit 1": part}) for part in [BLOCKED, BLOCKED, CLEAR, CLEAR, CLEAR]]

    assert alerts == [[]] * 5


def test_a_small_change_is_not_a_block():
    rules = ZoneRules(window=2, needed_hits=2, blocked_part=0.3)

    alerts = [rules.check({"Exit 1": 0.2}) for _ in range(4)]

    assert alerts == [[]] * 4


def test_a_zone_alerts_again_after_it_was_clear_long_enough():
    rules = ZoneRules(window=3, needed_hits=2, blocked_part=0.3)
    parts = [BLOCKED, BLOCKED, CLEAR, BLOCKED, CLEAR, CLEAR, BLOCKED, BLOCKED]

    alerts = [rules.check({"Exit 1": part}) for part in parts]

    # It stays blocked through one clear check. Clear in 2 of 3 checks ends the block.
    assert alerts == [[], ["Exit 1"], [], [], [], [], [], ["Exit 1"]]


def test_checks_where_the_zone_is_hidden_are_skipped():
    rules = ZoneRules(window=2, needed_hits=2, blocked_part=0.3)

    alerts = [rules.check({"Exit 1": part}) for part in [BLOCKED, None, None, BLOCKED]]

    assert alerts == [[], [], [], ["Exit 1"]]


def test_each_zone_is_counted_on_its_own():
    rules = ZoneRules(window=2, needed_hits=2, blocked_part=0.3)

    first = rules.check({"Exit 1": BLOCKED, "Hydrant 1": CLEAR})
    second = rules.check({"Exit 1": BLOCKED, "Hydrant 1": BLOCKED})
    third = rules.check({"Exit 1": BLOCKED, "Hydrant 1": BLOCKED})

    assert (first, second, third) == ([], ["Exit 1"], ["Hydrant 1"])


@pytest.mark.parametrize("needed_hits", [0, 5])
def test_zone_rules_refuse_needed_hits_outside_the_window(needed_hits):
    with pytest.raises(ValueError, match="needed_hits"):
        ZoneRules(window=4, needed_hits=needed_hits, blocked_part=0.3)
