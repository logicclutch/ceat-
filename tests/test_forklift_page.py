from safety.forklift_page import gap_between, mark_found, mark_people

FORKLIFT = {"label": "forklift", "score": 0.9, "box": [100, 100, 200, 200]}


def person(box: list) -> dict:
    return {"label": "person", "score": 0.8, "box": box}


def test_the_gap_between_boxes_is_zero_when_they_touch_or_overlap():
    assert gap_between([0, 0, 10, 10], [10, 0, 20, 10]) == 0
    assert gap_between([0, 0, 10, 10], [5, 5, 20, 20]) == 0


def test_the_gap_between_boxes_is_the_shortest_distance_between_their_edges():
    assert gap_between([0, 0, 10, 10], [13, 0, 20, 10]) == 3
    assert gap_between([0, 0, 10, 10], [13, 14, 20, 20]) == 5  # 3 across, 4 down


def test_a_person_closer_than_one_forklift_width_is_near():
    marked = mark_people([FORKLIFT, person([260, 100, 290, 200])])  # 60 away, width 100

    assert marked[1]["near"] is True


def test_a_person_further_than_one_forklift_width_is_clear():
    marked = mark_people([FORKLIFT, person([320, 100, 350, 200])])  # 120 away

    assert marked[1]["near"] is False


def test_the_driver_is_marked_and_never_near():
    driver = person([130, 90, 170, 150])  # feet high inside the forklift's box

    marked = mark_people([FORKLIFT, driver])

    assert marked[1]["driver"] is True
    assert "near" not in marked[1]


def test_people_are_clear_when_there_is_no_forklift():
    marked = mark_people([person([0, 0, 10, 50])])

    assert marked[0]["near"] is False


def test_forklift_boxes_are_kept_as_they_are():
    assert mark_people([FORKLIFT])[0] == FORKLIFT


def test_every_look_is_marked_and_the_rest_is_kept():
    found = {"width": 640, "seconds": 2,
             "looks": [{"time": 0.5, "boxes": [FORKLIFT, person([210, 100, 240, 200])]}]}

    marked = mark_found(found)

    assert marked["width"] == 640
    assert marked["looks"][0]["time"] == 0.5
    assert marked["looks"][0]["boxes"][1]["near"] is True
    assert "near" not in found["looks"][0]["boxes"][1]  # the original is not changed
