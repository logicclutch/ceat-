import math

import pytest

from safety.near_miss import (
    NearSide,
    Paths,
    Shape,
    closest_gap,
    find_near_misses,
    forklift_shape,
    gap_to_shape,
    is_moving,
)

# A forklift 4 m long and 2 m wide, with its middle at (0, 0), driving along x.
ALONG_X = Shape(middle=(0, 0), along=(1, 0), length=4, width=2)
# The same forklift turned to drive along y.
ALONG_Y = Shape(middle=(0, 0), along=(0, 1), length=4, width=2)


@pytest.mark.parametrize(
    "shape, point, gap",
    [
        (ALONG_X, (5, 0), 3),
        (ALONG_X, (0, 3), 2),
        (ALONG_X, (5, 4), math.hypot(3, 3)),
        (ALONG_X, (1, 0.5), 0),
        (ALONG_Y, (0, -5), 3),
        (ALONG_Y, (3, 0), 2),
    ],
    ids=["in-front", "beside", "past-a-corner", "inside", "turned-in-front", "turned-beside"],
)
def test_gap_is_measured_to_the_nearest_part_of_the_shape(shape, point, gap):
    assert gap_to_shape(point, shape) == pytest.approx(gap)


# The camera sees the forklift's near side at (0, 0). Away from the camera is +y.
NEAR = NearSide(middle=(0, 0), away=(0, 1))


def test_a_forklift_driving_away_reaches_its_length_back():
    shape = forklift_shape(NEAR, speed=(0, 2), length=3.5, width=1.2)

    assert shape.along == pytest.approx((0, 1))
    assert shape.middle == pytest.approx((0, 1.75))


def test_a_forklift_driving_across_the_view_reaches_its_width_back():
    shape = forklift_shape(NEAR, speed=(-2, 0), length=3.5, width=1.2)

    assert shape.along == pytest.approx((-1, 0))
    assert shape.middle == pytest.approx((0, 0.6))


def test_a_turned_forklift_reaches_back_to_its_far_corner():
    shape = forklift_shape(NEAR, speed=(1, 1), length=3.5, width=1.2)

    # Seen at 45 degrees, both the length and the width reach back a little.
    assert shape.middle == pytest.approx((0, (3.5 + 1.2) / 2 * math.sqrt(0.5)))


def test_a_forklift_with_no_speed_faces_away_from_the_camera():
    shape = forklift_shape(NEAR, speed=(0, 0), length=3.5, width=1.2)

    assert shape.along == pytest.approx((0, 1))
    assert shape.middle == pytest.approx((0, 1.75))


def test_closest_gap_is_the_gap_now_when_nothing_moves():
    assert closest_gap((0, 4), (0, 0), ALONG_X, (0, 0), look_ahead=1.5) == pytest.approx(3)


def test_closest_gap_looks_ahead_when_they_head_for_each_other():
    # The forklift drives at 2 m/s towards a person standing 3 m in front of it.
    assert closest_gap((5, 0), (0, 0), ALONG_X, (2, 0), look_ahead=1.0) == pytest.approx(1)


def test_closest_gap_stays_the_gap_now_when_they_move_apart():
    assert closest_gap((5, 0), (1, 0), ALONG_X, (0, 0), look_ahead=1.5) == pytest.approx(3)


def make_paths(tracks):
    """Paths from {id: [(seconds, spot), ...]}."""
    paths = Paths(keep_seconds=1.0)
    for item_id, track in tracks.items():
        for seconds, spot in track:
            paths.add(item_id, seconds, spot)
    return paths


def test_speed_is_the_move_over_the_kept_time():
    paths = make_paths({7: [(0.0, (0, 0)), (0.5, (1, 0)), (1.0, (2, 2))]})

    assert paths.speed(7) == pytest.approx((2, 2))


def test_spots_older_than_the_kept_time_are_dropped():
    paths = make_paths({7: [(0.0, (100, 100)), (1.5, (0, 0)), (2.0, (1, 0))]})

    assert paths.speed(7) == pytest.approx((2, 0))


def test_speed_is_zero_with_only_one_spot():
    paths = make_paths({7: [(0.0, (3, 3))]})

    assert paths.speed(7) == (0, 0)


def test_a_forgotten_id_starts_a_new_path():
    paths = make_paths({7: [(0.0, (0, 0))]})

    paths.forget([7])
    paths.add(7, 0.5, (5, 0))

    assert paths.speed(7) == (0, 0)


def test_moving_means_at_least_the_set_speed():
    assert is_moving((0, 0.6), min_speed=0.5)
    assert not is_moving((0.1, 0.1), min_speed=0.5)


RULES = {
    "near_metres": 2.0,
    "look_ahead_seconds": 0.0,
    "forklift_moving_speed": 0.5,
    "forklift_length": 3.0,
    "forklift_width": 1.0,
}


def forklift_driving(speed_x, speed_y):
    """Forklift 2, whose near side middle reached (0, 0) after driving for a second."""
    return make_paths({2: [(0.0, (-speed_x, -speed_y)), (1.0, (0, 0))]})


def standing_at(spot):
    return make_paths({4: [(1.0, spot)]})


def test_a_person_in_front_of_the_forks_of_a_forklift_driving_away_is_a_near_miss():
    # The forks are 3 m behind the near side, at y = 3. The person is 1.5 m past them.
    problems, details = find_near_misses(
        {4: (0, 4.5)}, {2: NEAR}, standing_at((0, 4.5)), forklift_driving(0, 1), RULES
    )

    assert problems == {4: {"forklift 2"}}
    assert details == {(4, "forklift 2"): (2, pytest.approx(1.5))}


def test_a_stopped_forklift_is_not_a_near_miss():
    problems, details = find_near_misses(
        {4: (0, 4.5)}, {2: NEAR}, standing_at((0, 4.5)), forklift_driving(0, 0.1), RULES
    )

    assert problems == {4: set()}
    assert details == {}


def test_a_person_far_from_the_forklift_is_not_a_near_miss():
    problems, _ = find_near_misses(
        {4: (0, 10)}, {2: NEAR}, standing_at((0, 10)), forklift_driving(0, 1), RULES
    )

    assert problems == {4: set()}


def test_behind_a_forklift_driving_across_the_view_only_its_width_counts():
    # 3.5 m behind the near side: past the 1 m width, but not past the 3 m length.
    feet = {4: (0, 3.5)}
    person = standing_at((0, 3.5))

    across, _ = find_near_misses(feet, {2: NEAR}, person, forklift_driving(1, 0), RULES)
    away, details = find_near_misses(feet, {2: NEAR}, person, forklift_driving(0, 1), RULES)

    assert across == {4: set()}  # gap 2.5 m
    assert away == {4: {"forklift 2"}}
    assert details[4, "forklift 2"] == (2, pytest.approx(0.5))


def test_heading_for_each_other_counts_before_they_are_close():
    # 4 m past the forks now, and the forklift drives at 2 m/s towards the person.
    feet = {4: (0, 7)}
    person = standing_at((0, 7))
    forklift = forklift_driving(0, 2)
    look_ahead = RULES | {"look_ahead_seconds": 1.5}

    now_only, _ = find_near_misses(feet, {2: NEAR}, person, forklift, RULES)
    ahead, details = find_near_misses(feet, {2: NEAR}, person, forklift, look_ahead)

    assert now_only == {4: set()}
    assert ahead == {4: {"forklift 2"}}
    assert details[4, "forklift 2"] == (2, pytest.approx(1.0))
