import pytest

from safety.detector import Detection
from safety.ppe_rules import PersonRules, WornMemory, head_seen, missing_ppe, worn_items

# A person crop 100 pixels tall. PPE boxes are measured inside the crop.
PERSON_HEIGHT = 100


def item(label, top, bottom):
    return Detection(label, 0.9, (10, top, 30, bottom))


HELMET_ON_HEAD = item("helmet", 0, 15)  # centre at 0.075 of the height
HELMET_IN_HAND = item("helmet", 45, 60)  # centre at 0.525, carried, not worn
VEST = item("vest", 25, 55)
SHOES = item("shoes", 90, 100)
GLOVES_LOW = item("gloves", 50, 58)
HEAD = item("head", 0, 20)


def test_everything_worn_in_the_right_place_is_found():
    items = [HELMET_ON_HEAD, VEST, SHOES]

    assert worn_items(PERSON_HEIGHT, items) == {"helmet", "vest", "shoes"}


def test_the_models_safety_vest_label_counts_as_a_vest():
    assert worn_items(PERSON_HEIGHT, [item("safety-vest", 25, 55)]) == {"vest"}


def test_a_carried_helmet_does_not_count():
    assert worn_items(PERSON_HEIGHT, [HELMET_IN_HAND, VEST]) == {"vest"}


def test_gloves_count_anywhere_on_the_body():
    assert worn_items(PERSON_HEIGHT, [GLOVES_LOW]) == {"gloves"}


def test_items_the_rules_do_not_know_are_ignored():
    items = [item("person", 0, 100), HEAD, HELMET_ON_HEAD]

    assert worn_items(PERSON_HEIGHT, items) == {"helmet"}


def test_only_items_the_area_needs_are_reported():
    assert missing_ppe({"vest"}, ["helmet"]) == {"no helmet"}
    assert missing_ppe({"helmet", "vest"}, ["helmet", "vest"]) == set()


def test_a_head_or_a_helmet_at_the_top_means_the_head_is_seen():
    assert head_seen(PERSON_HEIGHT, [HEAD, VEST])
    assert head_seen(PERSON_HEIGHT, [HELMET_ON_HEAD])


def test_no_head_means_the_head_is_not_seen():
    # The head is outside the picture, hidden, or this is not a person at all:
    # the model once took a column of fire for one.
    assert not head_seen(PERSON_HEIGHT, [VEST])
    assert not head_seen(PERSON_HEIGHT, [])


def test_a_head_low_in_the_box_is_someone_elses():
    # E.g. a person further back, whose head is inside this person's box.
    assert not head_seen(PERSON_HEIGHT, [item("head", 50, 65)])


def test_a_helmet_seen_once_stays_worn_while_the_person_is_tracked():
    # Near the camera the helmet is clear. Walking away, the head gets too small to see it.
    memory = WornMemory()

    assert memory.add(7, {"helmet"}) == {"helmet"}
    assert memory.add(7, set()) == {"helmet"}
    assert memory.add(7, {"vest"}) == {"helmet", "vest"}


def test_each_person_has_their_own_memory():
    memory = WornMemory()
    memory.add(1, {"helmet"})

    assert memory.add(2, set()) == set()


def test_a_forgotten_person_starts_again_with_nothing():
    memory = WornMemory()
    memory.add(1, {"helmet"})

    memory.forget([1])

    assert memory.add(1, set()) == set()


def make_rules():
    return PersonRules(window=3, needed_hits=2)


def test_alerts_when_a_problem_lasts():
    rules = make_rules()

    first = rules.check({1: {"no helmet"}})
    second = rules.check({1: {"no helmet"}})

    assert first == []
    assert second == [(1, "no helmet")]


def test_alerts_only_once_per_person_and_problem():
    rules = make_rules()
    results = [rules.check({1: {"no helmet"}}) for _ in range(6)]

    assert sum(len(result) for result in results) == 1


def test_a_problem_seen_once_in_a_while_does_not_alert():
    rules = make_rules()
    results = [rules.check({1: problems}) for problems in [{"no vest"}, set(), set(), {"no vest"}]]

    assert all(result == [] for result in results)


def test_each_person_gets_their_own_alert():
    rules = make_rules()
    rules.check({1: {"no helmet"}, 2: {"no helmet"}})

    assert rules.check({1: {"no helmet"}, 2: {"no helmet"}}) == [(1, "no helmet"), (2, "no helmet")]


def test_a_forgotten_person_can_alert_again_with_the_same_id():
    rules = make_rules()
    rules.check({1: {"no helmet"}})
    rules.check({1: {"no helmet"}})

    rules.forget([1])
    rules.check({1: {"no helmet"}})

    assert rules.check({1: {"no helmet"}}) == [(1, "no helmet")]


@pytest.mark.parametrize("needed_hits", [0, 4])
def test_needed_hits_must_fit_in_the_window(needed_hits):
    with pytest.raises(ValueError, match="needed_hits"):
        PersonRules(window=3, needed_hits=needed_hits)
