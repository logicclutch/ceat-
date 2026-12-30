import sqlite3
import threading
from datetime import datetime, timedelta

import pytest

from safety.event_store import EventStore
from tests.helpers import read_alerts

START = datetime(2026, 12, 24, 10, 0, 0)


def later(seconds):
    return START + timedelta(seconds=seconds)


@pytest.fixture
def store(tmp_path):
    return EventStore(tmp_path / "events")


def everything(store):
    return store.between(datetime.min, datetime.max)


def test_a_first_alert_makes_a_new_event(store):
    event_id = store.add(START, "mixer_1", "Mixing", "smoke", 0.81)

    [event] = everything(store)
    assert event["id"] == event_id
    assert event["time"] == event["last_time"] == "2026-12-24T10:00:00"
    assert (event["camera"], event["area"], event["label"]) == ("mixer_1", "Mixing", "smoke")
    assert event["kind"] == "fire"
    assert event["score"] == 0.81
    assert event["alerts"] == 1
    assert event["review"] == "new"
    assert event["photo"] == ""


def test_alerts_of_one_kind_on_one_camera_close_together_are_one_event(store):
    first = store.add(START, "mixer_1", "Mixing", "smoke", 0.6)
    second = store.add(later(30), "mixer_1", "Mixing", "fire", 0.9)
    # 110 seconds after the last alert, so still the same event.
    third = store.add(later(140), "mixer_1", "Mixing", "fire", 0.7)

    assert first is not None
    assert second is None
    assert third is None
    [event] = everything(store)
    assert event["label"] == "smoke"  # the first alert names the event
    assert event["alerts"] == 3
    assert event["score"] == 0.9  # the highest
    assert event["last_time"] == "2026-12-24T10:02:20"


def test_more_than_2_minutes_after_the_last_alert_is_a_new_event(store):
    store.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    assert store.add(later(121), "mixer_1", "Mixing", "smoke", 0.6) is not None
    assert len(everything(store)) == 2


def test_other_cameras_and_other_kinds_are_other_events(store):
    store.add(START, "mixer_1", "Mixing", "smoke", 0.6)
    store.add(later(1), "mixer_2", "Mixing", "smoke", 0.6)
    store.add(later(2), "mixer_1", "Mixing", "no helmet", 0.6)

    assert len(everything(store)) == 3


def test_every_alert_is_kept_even_when_grouped(store, tmp_path):
    store.add(START, "mixer_1", "Mixing", "no helmet", 0.8)
    store.add(later(5), "mixer_1", "Mixing", "no vest", 0.7)

    alerts = read_alerts(tmp_path / "events")

    assert [alert["label"] for alert in alerts] == ["no helmet", "no vest"]
    assert len(everything(store)) == 1


def test_an_older_alert_added_late_is_not_put_in_a_newer_event(store):
    # Times can arrive out of order, e.g. in the demo. An event cannot start after its alerts.
    store.add(later(60), "mixer_1", "Mixing", "smoke", 0.6)
    store.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    assert len(everything(store)) == 2


def test_between_gives_events_that_started_in_that_time_oldest_first(store):
    store.add(later(3600), "mixer_1", "Mixing", "smoke", 0.6)
    store.add(START, "press_4", "Curing", "no helmet", 0.6)
    store.add(later(7200), "dock_1", "Warehouse", "near-miss: 1.2 m", 0.6)

    events = store.between(START, later(7200))

    assert [event["time"][11:] for event in events] == ["10:00:00", "11:00:00"]


def test_newest_first_from_one_area_and_some_kinds(store):
    store.add(START, "mixer_1", "Mixing", "smoke", 0.6)
    store.add(later(600), "mixer_1", "Mixing", "no helmet", 0.6)
    store.add(later(1200), "press_4", "Curing", "in restricted area: Press 4", 0.6)
    store.add(later(1800), "dock_1", "Warehouse", "near-miss: 1.2 m", 0.6)

    def labels(events):
        return [event["label"] for event in events]

    assert labels(store.newest(2)) == ["near-miss: 1.2 m", "in restricted area: Press 4"]
    assert labels(store.newest(10, area="Mixing")) == ["no helmet", "smoke"]
    newest = store.newest(10, kinds=["ppe", "zone"])
    assert labels(newest) == ["in restricted area: Press 4", "no helmet"]
    assert labels(store.newest(10, area="Mixing", kinds=["fire"])) == ["smoke"]


def test_photo_and_spot_are_saved(store):
    event_id = store.add(START, "dock_1", "Warehouse", "near-miss: 1.2 m", 0.6, spot=(0.25, 0.75))
    store.set_photo(event_id, "events/photos/a.jpg")

    [event] = everything(store)

    assert event["photo"] == "events/photos/a.jpg"
    assert (event["spot_x"], event["spot_y"]) == (0.25, 0.75)


def test_events_without_a_spot_have_none(store):
    store.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    [event] = everything(store)

    assert (event["spot_x"], event["spot_y"]) == (None, None)


def test_review_is_saved_with_who_and_when(store):
    event_id = store.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    event = store.set_review(event_id, "confirmed", "Asha", later(60))

    assert event["review"] == "confirmed"
    assert event["reviewed_by"] == "Asha"
    assert event["reviewed_at"] == "2026-12-24T10:01:00"
    assert everything(store)[0]["review"] == "confirmed"


def test_a_review_can_be_changed(store):
    event_id = store.add(START, "mixer_1", "Mixing", "smoke", 0.6)
    store.set_review(event_id, "confirmed", "Asha", START)

    event = store.set_review(event_id, "false_alarm", "Ravi", later(60))

    assert (event["review"], event["reviewed_by"]) == ("false_alarm", "Ravi")


def test_review_of_a_missing_event_gives_none(store):
    assert store.set_review(99, "confirmed", "Asha", START) is None


def test_unknown_review_is_refused(store):
    event_id = store.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    with pytest.raises(sqlite3.IntegrityError):
        store.set_review(event_id, "maybe", "Asha", START)


def test_two_programs_share_one_database(tmp_path):
    check = EventStore(tmp_path / "events")
    web_page = EventStore(tmp_path / "events")

    check.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    assert len(everything(web_page)) == 1


def test_many_camera_threads_can_save_at_once(store):
    def save_alerts(camera):
        for step in range(20):  # 10 minutes apart, so each alert is a new event
            store.add(later(step * 600), camera, "Mixing", "smoke", 0.6)

    threads = [threading.Thread(target=save_alerts, args=(f"mixer_{n}",)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(everything(store)) == 80


def test_renaming_a_camera_moves_its_past_events(store):
    store.add(START, "dock_1", "Warehouse", "blocked: Exit 1", 0.9)
    store.add(START, "mixer_1", "Mixing", "smoke", 0.6)

    store.rename_camera("dock_1", "dock_east")

    assert [event["camera"] for event in everything(store)] == ["dock_east", "mixer_1"]
