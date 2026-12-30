from safety.ppe_page import mark_found, mark_people
from safety.ppe_rules import WornMemory
from safety.tracker import Tracker

REQUIRED = ["helmet", "vest"]
PERSON = {"label": "person", "score": 0.9, "box": [100, 100, 200, 400]}  # 300 pixels tall
HELMET = {"label": "helmet", "score": 0.8, "box": [130, 100, 170, 140]}  # on top of the head
VEST = {"label": "safety-vest", "score": 0.7, "box": [110, 180, 190, 300]}  # on the body
SIZE = (640, 480)
HEAD = {"label": "head", "score": 0.8, "box": [130, 100, 170, 140]}
RULES = {"min_person_height": 120, "track_max_move": 0.6, "track_forget_after": 6}


def mark(boxes, required=REQUIRED):
    """Mark one look's boxes for an area that needs `required`, with no zones."""
    tracker = Tracker(max_move=0.6, forget_after=6)
    return mark_people(boxes, required, 120, [], SIZE, tracker, WornMemory())


def test_a_person_with_nothing_on_misses_everything_their_area_needs():
    marked = mark([PERSON, HEAD])

    assert marked == [{**PERSON, "missing": ["helmet", "vest"], "zones": []}]


def test_a_person_wearing_everything_misses_nothing():
    marked = mark([PERSON, HELMET, VEST])

    assert marked[0] == {**PERSON, "missing": [], "zones": []}
    assert marked[1:] == [HELMET, VEST]  # the items are still drawn


def test_a_helmet_held_low_is_not_worn():
    in_hand = {**HELMET, "box": [130, 260, 170, 300]}

    marked = mark([PERSON, HEAD, in_hand, VEST])

    assert marked[0]["missing"] == ["helmet"]


def test_a_person_whose_head_is_not_seen_is_not_judged():
    # The head is outside the picture, or this is not a person at all.
    assert mark([PERSON, VEST])[0]["missing"] is None


def test_a_helmet_seen_in_an_earlier_look_still_counts_when_the_model_misses_it():
    # Near the camera the helmet is clear. Further away the head is too small to see it.
    found = {"width": 640, "height": 480,
             "looks": [{"time": 0, "boxes": [PERSON, HELMET]},
                       {"time": 0.2, "boxes": [PERSON, HEAD]}]}

    marked = mark_found(found, REQUIRED, RULES, zones=[])

    assert marked["looks"][1]["boxes"][0]["missing"] == ["vest"]


def test_bare_heads_are_left_out_so_they_do_not_hide_the_person():
    labels = [box["label"] for box in mark([PERSON, HEAD])]

    assert labels == ["person"]


def test_a_person_too_small_to_see_is_not_checked():
    far = {**PERSON, "box": [100, 100, 130, 150]}  # 50 pixels tall

    assert mark([far])[0]["missing"] is None


def test_an_area_that_needs_nothing_checks_nobody():
    assert mark([PERSON], required=[])[0]["missing"] is None


def test_each_person_gets_only_the_items_inside_their_own_box():
    other = {**PERSON, "box": [300, 100, 400, 400]}
    other_head = {**HEAD, "box": [330, 100, 370, 140]}

    marked = mark([PERSON, other, HELMET, VEST, other_head])

    assert marked[0]["missing"] == []
    assert marked[1]["missing"] == ["helmet", "vest"]


def test_every_look_is_marked_and_the_needed_items_are_sent():
    found = {"width": 640, "height": 480, "seconds": 1.0,
             "looks": [{"time": 0, "boxes": [PERSON, HEAD]}, {"time": 0.2, "boxes": []}]}

    marked = mark_found(found, REQUIRED, RULES, zones=[])

    assert marked["required"] == REQUIRED
    assert marked["looks"][0]["boxes"][0]["missing"] == ["helmet", "vest"]
    assert marked["looks"][1] == {"time": 0.2, "boxes": []}
    assert marked["width"] == 640
    assert "required" not in found  # the original is not changed


# PERSON's feet are at (150, 400): in a 640 x 480 picture, 0.23 across and 0.83 down.
PRESS_ZONE = {"name": "Press 4", "points": [[0.1, 0.7], [0.4, 0.7], [0.4, 0.95], [0.1, 0.95]]}
FAR_ZONE = {"name": "Mixer 1", "points": [[0.6, 0.1], [0.9, 0.1], [0.9, 0.4], [0.6, 0.4]]}


def found_with(boxes):
    return {"width": 640, "height": 480, "looks": [{"time": 0, "boxes": boxes}]}


def test_a_person_whose_feet_are_in_a_no_go_zone_is_marked_with_its_name():
    marked = mark_found(found_with([PERSON]), REQUIRED, RULES,
                        zones=[PRESS_ZONE, FAR_ZONE])

    assert marked["looks"][0]["boxes"][0]["zones"] == ["Press 4"]


def test_a_person_outside_every_zone_has_no_zones():
    marked = mark_found(found_with([PERSON]), REQUIRED, RULES, zones=[FAR_ZONE])

    assert marked["looks"][0]["boxes"][0]["zones"] == []


def test_the_zones_are_sent_so_the_page_can_draw_them():
    marked = mark_found(found_with([]), REQUIRED, RULES, zones=[PRESS_ZONE])

    assert marked["zones"] == [PRESS_ZONE]


def test_a_person_too_small_for_ppe_is_still_checked_for_zones():
    far = {"label": "person", "score": 0.9, "box": [140, 380, 160, 400]}  # 20 pixels tall

    marked = mark_found(found_with([far]), REQUIRED, RULES, zones=[PRESS_ZONE])

    assert marked["looks"][0]["boxes"][0]["missing"] is None
    assert marked["looks"][0]["boxes"][0]["zones"] == ["Press 4"]
