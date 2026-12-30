from safety.tracker import Tracker

# Boxes are (left, top, right, bottom). A person box here is 40 wide and 100 tall.
NEAR_DOOR = (0, 0, 40, 100)
NEAR_DOOR_MOVED = (20, 0, 60, 100)  # moved 20 pixels, 0.2 of a body height
FAR_AWAY = (300, 0, 340, 100)


def make_tracker():
    return Tracker(max_move=0.5, forget_after=3)


def test_same_person_keeps_the_same_id_when_moving_a_little():
    tracker = make_tracker()

    first = tracker.update([NEAR_DOOR])
    second = tracker.update([NEAR_DOOR_MOVED])

    assert first == second == [1]


def test_a_person_who_moves_too_far_is_someone_new():
    tracker = make_tracker()

    tracker.update([NEAR_DOOR])

    assert tracker.update([FAR_AWAY]) == [2]


def test_two_people_keep_their_own_ids():
    tracker = make_tracker()
    tracker.update([NEAR_DOOR, FAR_AWAY])

    # Same people, listed in the other order and both moved a little.
    ids = tracker.update([(310, 0, 350, 100), NEAR_DOOR_MOVED])

    assert ids == [2, 1]


def test_each_old_person_is_matched_only_once():
    tracker = make_tracker()
    tracker.update([NEAR_DOOR])

    ids = tracker.update([NEAR_DOOR, NEAR_DOOR_MOVED])

    assert ids == [1, 2]


def test_a_person_missed_for_a_short_time_keeps_their_id():
    tracker = make_tracker()
    tracker.update([NEAR_DOOR])
    tracker.update([])
    tracker.update([])

    assert tracker.update([NEAR_DOOR]) == [1]
    assert tracker.ended_ids == []


def test_a_person_missed_for_too_long_is_forgotten():
    tracker = make_tracker()
    tracker.update([NEAR_DOOR])
    tracker.update([])
    tracker.update([])

    tracker.update([])

    assert tracker.ended_ids == [1]
    assert tracker.update([NEAR_DOOR]) == [2]
