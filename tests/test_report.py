import csv
import io
from datetime import date

from safety.report import chosen_events, make_report, report_csv
from safety.shifts import make_shifts
from tests.helpers import at

DAY = date(2026, 12, 20)
SHIFTS = make_shifts([
    {"name": "A", "start": "06:00"},
    {"name": "B", "start": "14:00"},
    {"name": "C", "start": "22:00"},
])


def event(day, hour, camera, label, review="new"):
    return {
        "id": hour, "time": at(day, hour), "camera": camera, "area": "Mixing", "label": label,
        "score": 0.9, "kind": "alert", "alerts": 1, "review": review, "reviewed_by": None,
        "photo": None,
    }


EVENTS = [
    event(DAY, 7, "mixer_1", "smoke"),
    event(DAY, 7, "mixer_1", "no helmet", "confirmed"),
    event(date(2026, 12, 21), 15, "mixer_2", "fire", "false_alarm"),
    event(date(2026, 12, 21), 23, "mixer_2", "near-miss: 1.2 m"),
]


def test_events_are_chosen_by_camera_and_check():
    assert len(chosen_events(EVENTS, None, None)) == 4
    assert [e["label"] for e in chosen_events(EVENTS, "mixer_2", None)] == [
        "fire", "near-miss: 1.2 m"]
    assert [e["label"] for e in chosen_events(EVENTS, None, "fire")] == ["smoke", "fire"]
    assert [e["label"] for e in chosen_events(EVENTS, "mixer_1", "fire")] == ["smoke"]


def test_the_tiles_count_every_alert_and_its_review():
    report = make_report(EVENTS, DAY, 2, SHIFTS, confirmed_only=False)

    assert report["totals"] == {"alerts": 4, "new": 2, "confirmed": 1, "false_alarm": 1}
    assert (report["first_day"], report["last_day"], report["days"]) == (
        "2026-12-20", "2026-12-21", 2)


def test_the_charts_leave_out_false_alarms():
    report = make_report(EVENTS, DAY, 2, SHIFTS, confirmed_only=False)

    assert report["by_day"] == [
        {"day": "2026-12-20", "count": 2},
        {"day": "2026-12-21", "count": 1},
    ]
    assert report["by_check"] == {"fire": 1, "ppe": 1, "zone": 0, "forklift": 1, "exit": 0}
    assert report["by_hour"][7] == 2 and report["by_hour"][23] == 1 and sum(report["by_hour"]) == 3
    assert report["by_camera"] == [{"name": "mixer_1", "count": 2}, {"name": "mixer_2", "count": 1}]
    assert [(s["name"], s["count"]) for s in report["by_shift"]] == [("A", 2), ("B", 0), ("C", 1)]


def test_confirmed_only_charts_count_only_confirmed_alerts():
    report = make_report(EVENTS, DAY, 2, SHIFTS, confirmed_only=True)

    assert report["by_check"]["ppe"] == 1
    assert sum(report["by_check"].values()) == 1
    # The tiles still count everything, so the safety team sees what is left to review.
    assert report["totals"]["alerts"] == 4


def test_the_list_shows_the_newest_alerts_first():
    report = make_report(EVENTS, DAY, 2, SHIFTS, confirmed_only=False)

    assert [e["label"] for e in report["events"]] == [
        "near-miss: 1.2 m", "fire", "no helmet", "smoke"]
    assert report["events"][0]["photo_url"] is None
    assert [e["check"] for e in report["events"]] == ["forklift", "fire", "ppe", "fire"]


def test_an_empty_report_has_zeros_not_errors():
    report = make_report([], DAY, 7, SHIFTS, confirmed_only=False)

    assert report["totals"] == {"alerts": 0, "new": 0, "confirmed": 0, "false_alarm": 0}
    assert len(report["by_day"]) == 7 and all(d["count"] == 0 for d in report["by_day"])
    assert report["by_camera"] == [] and report["events"] == []


def test_the_csv_has_one_row_per_alert_oldest_first():
    rows = list(csv.reader(io.StringIO(report_csv(EVENTS))))

    assert rows[0] == [
        "time", "camera", "area", "check", "label", "score", "review", "reviewed_by"]
    assert rows[1] == [at(DAY, 7), "mixer_1", "Mixing", "fire", "smoke", "0.9", "new", ""]
    assert rows[4][3:5] == ["forklift", "near-miss: 1.2 m"]
    assert len(rows) == 5


def test_the_csv_cannot_start_a_spreadsheet_formula():
    # A cell that starts with = + - or @ is run as a formula by Excel. Camera names
    # cannot start so, but an area typed in the settings could.
    bad = {**EVENTS[0], "area": "=HYPERLINK(\"x\")"}
    rows = list(csv.reader(io.StringIO(report_csv([bad]))))

    assert rows[1][2] == "'=HYPERLINK(\"x\")"
