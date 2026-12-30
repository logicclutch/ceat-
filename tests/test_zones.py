from safety.zones import zones_at

LEFT_HALF = {"name": "Left half", "points": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}
TRIANGLE = {"name": "Triangle", "points": [[0.6, 0.2], [0.9, 0.2], [0.9, 0.5]]}


def test_finds_the_zones_a_point_is_in():
    assert zones_at((0.25, 0.5), [LEFT_HALF, TRIANGLE]) == ["Left half"]
    assert zones_at((0.85, 0.25), [LEFT_HALF, TRIANGLE]) == ["Triangle"]
    assert zones_at((0.7, 0.9), [LEFT_HALF, TRIANGLE]) == []


def test_a_point_on_the_edge_counts_as_inside():
    assert zones_at((0.5, 0.5), [LEFT_HALF]) == ["Left half"]
