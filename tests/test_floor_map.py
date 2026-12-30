import pytest

from safety.floor_map import make_floor_map, to_floor, worst_error

# A camera looking down at a 6 m x 10 m patch of floor. The far edge looks
# shorter than the near edge, as it does in a real picture.
CORNERS = [
    {"picture": [0.2, 0.9], "floor": [0, 0]},
    {"picture": [0.8, 0.9], "floor": [6, 0]},
    {"picture": [0.7, 0.5], "floor": [6, 10]},
    {"picture": [0.3, 0.5], "floor": [0, 10]},
]


def test_marked_points_land_where_they_were_measured():
    floor_map = make_floor_map(CORNERS)

    for point in CORNERS:
        assert to_floor(floor_map, point["picture"]) == pytest.approx(point["floor"], abs=1e-6)


def test_a_spot_between_the_points_lands_between_them():
    floor_map = make_floor_map(CORNERS)

    # The middle of the near edge.
    assert to_floor(floor_map, (0.5, 0.9)) == pytest.approx((3, 0), abs=1e-6)


def test_works_when_the_horizon_is_in_the_picture():
    # The far edge is much shorter, so the floor's horizon is 30% down the picture.
    corners = [
        {"picture": [0.2, 0.9], "floor": [0, 0]},
        {"picture": [0.8, 0.9], "floor": [6, 0]},
        {"picture": [0.6, 0.5], "floor": [6, 10]},
        {"picture": [0.4, 0.5], "floor": [0, 10]},
    ]

    floor_map = make_floor_map(corners)

    assert to_floor(floor_map, (0.8, 0.9)) == pytest.approx((6, 0), abs=1e-6)
    assert to_floor(floor_map, (0.5, 0.1)) is None  # above the horizon: a wall, not the floor


def test_needs_at_least_4_points():
    with pytest.raises(ValueError, match="at least 4"):
        make_floor_map(CORNERS[:3])


@pytest.mark.parametrize(
    "points",
    [
        [{"picture": [x, 0.5], "floor": [x * 10, 0]} for x in (0.1, 0.3, 0.5, 0.7)],
        [CORNERS[0] | {"floor": [6, 0]}, CORNERS[1] | {"floor": [0, 0]}, *CORNERS[2:]],
        [CORNERS[0], CORNERS[0], CORNERS[2], CORNERS[3]],
    ],
    ids=["all-on-one-line", "swapped-floor-numbers", "same-spot-twice"],
)
def test_points_that_cannot_make_a_map_are_refused(points):
    with pytest.raises(ValueError, match="points"):
        make_floor_map(points)


def test_worst_error_shows_a_typo():
    middles = [{"picture": [0.5, 0.9], "floor": [3, 0]}, {"picture": [0.5, 0.5], "floor": [3, 10]}]
    good = CORNERS + middles
    typo = CORNERS + [middles[0], {"picture": [0.5, 0.5], "floor": [3, 7]}]  # 10 typed as 7

    assert worst_error(make_floor_map(good), good) < 0.01
    assert worst_error(make_floor_map(typo), typo) > 1
