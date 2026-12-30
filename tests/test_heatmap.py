import numpy as np

from safety.heatmap import draw_heatmap

GREY = np.full((90, 160, 3), 128, dtype=np.uint8)


def colour_change(picture):
    """How much each pixel differs from the plain grey picture."""
    return np.abs(picture.astype(int) - 128).sum(axis=2)


def test_no_spots_leave_the_picture_as_it_was():
    assert np.array_equal(draw_heatmap(GREY, []), GREY)


def test_the_heat_is_strongest_where_events_happened():
    heatmap = draw_heatmap(GREY, [(0.25, 0.5), (0.25, 0.5), (0.75, 0.5)])

    change = colour_change(heatmap)
    hot = change[45, 40]  # the spot with two events
    warm = change[45, 120]  # the spot with one event
    far = change[5, 80]  # top middle, far from both
    assert hot > warm > far


def test_spots_on_the_edge_stay_inside_the_picture():
    heatmap = draw_heatmap(GREY, [(1.0, 1.0), (0.0, 0.0)])

    change = colour_change(heatmap)
    assert change[89, 159] > 0
    assert change[0, 0] > 0


def test_the_original_picture_is_not_changed():
    picture = GREY.copy()

    draw_heatmap(picture, [(0.5, 0.5)])

    assert np.array_equal(picture, GREY)
