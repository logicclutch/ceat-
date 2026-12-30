import pytest

from safety.detector import Detection
from safety.fire_rules import FireRules


def fire(size=50):
    return Detection("fire", 0.9, (0, 0, size, size))


def smoke(size=50):
    return Detection("smoke", 0.9, (0, 0, size, size))


def steam(size=50):
    return Detection("steam", 0.9, (0, 0, size, size))


def make_rules(**changes):
    settings = {"window": 5, "needed_hits": 4, "smoke_min_growth": 0.8, "cooldown_checks": 10}
    settings.update(changes)
    return FireRules(**settings)


def run_checks(rules, frames):
    """Feed each frame's detections to the rules. Return the alerts for each check."""
    return [rules.check(detections) for detections in frames]


def test_fire_alerts_once_seen_in_enough_checks():
    results = run_checks(make_rules(), [[fire()]] * 4)

    assert results == [[], [], [], ["fire"]]


def test_no_alert_when_fire_is_seen_too_few_times():
    results = run_checks(make_rules(), [[fire()], [], [fire()], [], [fire()]])

    assert results == [[], [], [], [], []]


def test_steam_never_alerts():
    results = run_checks(make_rules(), [[steam()]] * 10)

    assert all(result == [] for result in results)


def test_shrinking_smoke_does_not_alert():
    # Last box 30 x 30 = 900 is far below 80% of the first, 50 x 50 = 2500.
    results = run_checks(make_rules(), [[smoke(50)], [smoke(45)], [smoke(40)], [smoke(30)]])

    assert results == [[], [], [], []]


def test_steady_smoke_alerts_even_if_the_box_jumps_a_little():
    results = run_checks(make_rules(), [[smoke(50)], [smoke(48)], [smoke(50)], [smoke(49)]])

    assert results[-1] == ["smoke"]


def test_growth_check_can_be_turned_off():
    rules = make_rules(smoke_min_growth=0)

    results = run_checks(rules, [[smoke(50)], [smoke(45)], [smoke(40)], [smoke(30)]])

    assert results[-1] == ["smoke"]


def test_shrinking_fire_still_alerts():
    results = run_checks(make_rules(), [[fire(50)], [fire(45)], [fire(40)], [fire(30)]])

    assert results[-1] == ["fire"]


def test_fire_and_smoke_alert_separately():
    results = run_checks(make_rules(), [[fire(), smoke()]] * 4)

    assert results[-1] == ["fire", "smoke"]


def test_cooldown_blocks_repeat_alerts_until_it_ends():
    results = run_checks(make_rules(cooldown_checks=10), [[fire()]] * 14)

    alert_checks = [number for number, result in enumerate(results, start=1) if result]
    assert alert_checks == [4, 14]


def test_no_alert_on_a_check_where_the_label_is_not_seen():
    # Alert on check 4. The cooldown of 5 checks ends at check 9, where 4 of
    # the last 5 checks saw fire, but check 9 itself did not. So we wait for
    # check 10, where fire is seen again.
    frames = [[fire()]] * 8 + [[]] + [[fire()]]
    results = run_checks(make_rules(cooldown_checks=5), frames)

    alert_checks = [number for number, result in enumerate(results, start=1) if result]
    assert alert_checks == [4, 10]


@pytest.mark.parametrize("needed_hits", [0, 6])
def test_needed_hits_must_fit_in_the_window(needed_hits):
    with pytest.raises(ValueError, match="needed_hits"):
        make_rules(window=5, needed_hits=needed_hits)
