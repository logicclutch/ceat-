from datetime import datetime, timedelta

import pytest

from tests.helpers import at, write_events


@pytest.fixture
def events(folders):
    """Three events today and one from 10 days ago."""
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


def report(client, query=""):
    response = client.get(f"/api/report?{query}")
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_the_report_counts_real_events_in_the_period(client, events):
    data = report(client, "days=7")

    assert data["totals"]["alerts"] == 3
    assert data["by_check"] == {"fire": 0, "ppe": 1, "zone": 1, "forklift": 1, "exit": 0}
    assert len(data["by_day"]) == 7


def test_a_longer_period_takes_in_older_events(client, events):
    assert report(client, "days=28")["by_check"]["fire"] == 1


def test_the_report_is_for_one_camera_or_one_check(client, events):
    assert report(client, "days=28&camera=mixer_1")["totals"]["alerts"] == 2
    assert report(client, "days=28&check=forklift")["totals"]["alerts"] == 1
    assert report(client, "days=28&camera=mixer_1&check=forklift")["totals"]["alerts"] == 0


def test_bad_choices_are_refused(client, events):
    assert client.get("/api/report?camera=nobody").status_code == 404
    assert client.get("/api/report?check=coffee").status_code == 422
    assert client.get("/api/report?days=0").status_code == 422
    assert client.get("/api/report?days=400").status_code == 422


def test_the_csv_holds_the_same_alerts(client, events):
    response = client.get("/api/report.csv?days=28&camera=mixer_1")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    lines = response.text.strip().splitlines()
    assert len(lines) == 3  # the heading and 2 alerts
    assert "no helmet" in lines[2]


def test_the_report_needs_a_sign_in(stranger, events):
    assert stranger.get("/api/report").status_code == 401
    assert stranger.get("/api/report.csv").status_code == 401


def test_a_report_can_cover_a_start_and_end_date(client, events):
    today = datetime.now().date()
    ten_days_ago = (today - timedelta(days=10)).isoformat()

    only_that_day = report(client, f"start={ten_days_ago}&end={ten_days_ago}")

    assert only_that_day["totals"]["alerts"] == 1
    assert only_that_day["first_day"] == ten_days_ago
    assert len(only_that_day["by_day"]) == 1
    assert report(client, f"start={ten_days_ago}&end={today}")["totals"]["alerts"] == 4


def test_the_report_has_a_row_for_each_date_newest_first(client, events):
    rows = report(client, "days=11")["by_date"]

    assert len(rows) == 11
    assert rows[0]["day"] == datetime.now().date().isoformat()
    assert rows[0]["alerts"] == 3
    assert rows[0]["ppe"] == 1 and rows[0]["new"] == 3
    assert rows[-1]["alerts"] == 1 and rows[-1]["fire"] == 1


def test_bad_dates_are_refused(client, events):
    today = datetime.now().date()
    tomorrow = today + timedelta(days=1)
    for query in [
        f"start={today}",
        f"start={today}&end={today - timedelta(days=1)}",
        f"start={today}&end={tomorrow}",
        f"start={today - timedelta(days=400)}&end={today}",
        "start=yesterday&end=today",
    ]:
        assert client.get(f"/api/report?{query}").status_code == 422, query


def test_the_csv_name_holds_the_dates(client, events):
    today = datetime.now().date()
    first = today - timedelta(days=10)

    response = client.get(f"/api/report.csv?start={first}&end={today}")

    assert f"ceat-report-{first}-to-{today}.csv" in response.headers["content-disposition"]
    assert len(response.text.strip().splitlines()) == 5
