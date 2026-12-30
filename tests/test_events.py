from pathlib import Path

import numpy as np

from safety.detector import Detection
from safety.events import EventLog, bottom_middle, draw_boxes
from tests.helpers import read_alerts

FIRE = Detection("fire", 0.91, (5, 5, 20, 20))
SMOKE = Detection("smoke", 0.7, (10, 10, 40, 40))
FRAME = np.zeros((48, 64, 3), dtype=np.uint8)


def saved_events(event_log):
    return event_log.store.newest(10)


def test_save_keeps_the_alert_and_a_photo(tmp_path):
    event_log = EventLog(tmp_path / "events")

    event_log.save("mixer_1", "Mixing", "fire", [FIRE, SMOKE], FRAME)

    [event] = saved_events(event_log)
    assert (event["camera"], event["area"], event["label"]) == ("mixer_1", "Mixing", "fire")
    assert event["score"] == 0.91  # the fire box, not the smoke box
    assert Path(event["photo"]).is_file()
    # The fire box's bottom middle: x = 12.5 of 64, y = 20 of 48.
    assert (event["spot_x"], event["spot_y"]) == (round(12.5 / 64, 4), round(20 / 48, 4))


def test_a_repeat_alert_joins_the_event_without_a_new_photo(tmp_path):
    event_log = EventLog(tmp_path / "events")

    event_log.save("mixer_1", "Mixing", "fire", [FIRE, SMOKE], FRAME)
    event_log.save("mixer_1", "Mixing", "smoke", [FIRE, SMOKE], FRAME)

    [event] = saved_events(event_log)
    assert event["alerts"] == 2
    assert [alert["label"] for alert in read_alerts(tmp_path / "events")] == ["fire", "smoke"]
    assert len(list((tmp_path / "events" / "photos").iterdir())) == 1


def test_alerts_on_two_cameras_at_once_keep_both_photos(tmp_path):
    event_log = EventLog(tmp_path / "events")

    event_log.save("mixer_1", "Mixing", "fire", [FIRE], FRAME)
    event_log.save("mixer_2", "Mixing", "fire", [FIRE], FRAME)

    assert len(saved_events(event_log)) == 2
    assert len(list((tmp_path / "events" / "photos").iterdir())) == 2


def test_photo_names_are_safe_even_for_odd_labels(tmp_path):
    event_log = EventLog(tmp_path / "events")
    label = "in restricted area: ../Mixer 1"

    event_log.save("mixer_1", "Mixing", label, [Detection(label, 0.8, (5, 5, 20, 20))], FRAME)

    photo = Path(saved_events(event_log)[0]["photo"])
    assert photo.parent == tmp_path / "events" / "photos"
    assert photo.name.endswith("-mixer_1-in_restricted_area_Mixer_1.jpg")


def test_bottom_middle_is_where_the_box_meets_the_floor():
    assert bottom_middle((10, 20, 30, 40), (100, 200, 3)) == (0.1, 0.4)


def test_draw_boxes_does_not_change_the_original_frame():
    frame = FRAME.copy()

    photo = draw_boxes(frame, [FIRE])

    assert frame.sum() == 0
    assert photo.sum() > 0
