from datetime import datetime, timedelta
from io import BytesIO

import openpyxl
import pytest

from tests.helpers import at, write_events


@pytest.fixture
def events(folders):
    """Three events today and one from 10 days ago. IDs 1 to 4, oldest first."""
    tmp_path, _ = folders
    today = datetime.now().date()
    return write_events(
        tmp_path / "events",
        [
            [at(today - timedelta(days=10), 9), "mixer_1", "Mixing", "smoke", "0.8", ""],
            [at(today, 0), "mixer_1", "Mixing", "no helmet", "0.9", ""],
            [at(today, 1), "press_4", "Curing", "in restricted area: Press 4", "0.7", ""],
            [at(today, 2), "dock_1", "Warehouse", "near-miss: 1.2 m", "0.6", ""],
        ],
    )


def review(client, event_id, choice):
    return client.post(f"/api/events/{event_id}/review", json={"review": choice})


def test_a_review_is_saved_with_who_made_it(client, events):
    response = review(client, 2, "confirmed")

    assert response.status_code == 200
    event = response.json()["data"]
    assert (event["id"], event["review"], event["reviewed_by"]) == (2, "confirmed", "Asha")
    assert client.get("/api/events?limit=10").json()["data"][2]["review"] == "confirmed"


def test_events_on_the_page_carry_their_review_and_alert_count(client, events):
    event = client.get("/api/events?limit=1").json()["data"][0]

    assert (event["id"], event["review"], event["alerts"]) == (4, "new", 1)


def test_bad_reviews_are_refused(client, events):
    assert review(client, 99, "confirmed").status_code == 404
    assert review(client, 2, "maybe").status_code == 422


def test_check_5_needs_a_sign_in(stranger, events):
    for path in ["/api/trends", "/api/report.xlsx", "/api/report.pdf",
                 "/api/cameras/mixer_1/heatmap"]:
        assert stranger.get(path).status_code == 401, path
    assert review(stranger, 2, "confirmed").status_code == 401


def test_trends_leave_out_false_alarms(client, events):
    review(client, 2, "confirmed")
    review(client, 3, "false_alarm")

    data = client.get("/api/trends?days=7").json()["data"]

    assert data["trends"]["total"] == 2  # the confirmed one and the new one
    assert data["reviews"] == {"new": 1, "confirmed": 1, "false_alarm": 1}
    assert data["cameras"] == [
        {"name": "mixer_1", "area": "Mixing", "count": 1},
        {"name": "press_4", "area": "Curing", "count": 0},
        {"name": "dock_1", "area": "Warehouse", "count": 1},
    ]


def test_trends_can_count_only_confirmed_events(client, events):
    review(client, 2, "confirmed")

    data = client.get("/api/trends?days=7&confirmed_only=true").json()["data"]

    assert data["trends"]["total"] == 1
    assert data["trends"]["by_type"][0]["name"] == "no helmet"


def test_trends_for_one_area(client, events):
    data = client.get("/api/trends?days=28&area=Mixing").json()["data"]

    assert data["trends"]["total"] == 2  # today's helmet and the smoke 10 days ago
    assert [camera["name"] for camera in data["cameras"]] == ["mixer_1"]


def test_trends_need_a_known_area_and_at_least_a_week(client, events):
    assert client.get("/api/trends?area=Nowhere").status_code == 404
    assert client.get("/api/trends?days=6").status_code == 422
    assert client.get("/api/trends?days=367").status_code == 422


def test_heatmap_is_the_camera_picture(client, events):
    response = client.get("/api/cameras/mixer_1/heatmap?days=7")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"
    assert response.content[:2] == b"\xff\xd8"


def test_heatmap_of_a_camera_that_cannot_be_reached(client, events):
    assert client.get("/api/cameras/press_4/heatmap").status_code == 503
    assert client.get("/api/cameras/nobody/heatmap").status_code == 404


def test_excel_report_counts_only_confirmed_events(client, events):
    review(client, 2, "confirmed")
    review(client, 3, "false_alarm")

    response = client.get("/api/report.xlsx?days=7")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in response.headers["content-disposition"]
    assert ".xlsx" in response.headers["content-disposition"]
    book = openpyxl.load_workbook(BytesIO(response.content))
    summary = [row[0].value for row in book["Summary"].iter_rows()]
    assert "Confirmed events: 1" in summary
    assert "Not counted, marked as false alarms: 1" in summary
    assert "Not counted, not reviewed yet: 1" in summary
    assert any(line.endswith("by Asha") for line in summary)
    events_sheet = list(book["Events"].values)
    assert len(events_sheet) == 2  # the column names and the one confirmed event
    assert events_sheet[1][0] == 2
    assert events_sheet[1][2] == "C"  # midnight is in the night shift


def test_pdf_report(client, events):
    response = client.get("/api/report.pdf?days=28&area=Curing")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")


def test_reports_need_a_known_area(client, events):
    assert client.get("/api/report.pdf?area=Nowhere").status_code == 404
    assert client.get("/api/report.xlsx?area=Nowhere").status_code == 404


def test_audit_reports_can_cover_a_start_and_end_date(client, events):
    today = datetime.now().date()
    first = today - timedelta(days=13)

    response = client.get(f"/api/report.pdf?start={first}&end={today}")

    assert response.status_code == 200
    assert str(first) in response.headers["content-disposition"]
    assert client.get(f"/api/report.xlsx?start={first}&end={today}").status_code == 200


def test_audit_reports_need_a_week_or_more(client, events):
    today = datetime.now().date()

    response = client.get(f"/api/report.pdf?start={today - timedelta(days=3)}&end={today}")

    assert response.status_code == 422
