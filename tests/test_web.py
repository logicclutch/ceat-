import json
import re
from datetime import datetime, timedelta

import pytest

from safety import auth
from safety.web import OPEN_TO_ALL
from tests.helpers import USER, at, write_events

ZONE = {"name": "Mixer 1 rollers", "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.6]]}
# A 6 m x 10 m patch of floor, and 2 more points in the middle of its edges.
FLOOR_POINTS = [
    {"picture": [0.2, 0.9], "floor": [0, 0]},
    {"picture": [0.8, 0.9], "floor": [6, 0]},
    {"picture": [0.7, 0.5], "floor": [6, 10]},
    {"picture": [0.3, 0.5], "floor": [0, 10]},
    {"picture": [0.5, 0.9], "floor": [3, 0]},
    {"picture": [0.5, 0.5], "floor": [3, 10]},
]


def sign_in(client, password):
    return client.post("/api/login", json={"email": USER["email"], "password": password})


def test_home_page_is_served(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "Safety Watch" in response.text


def test_browser_checks_for_new_page_files_every_time(client, stranger):
    # Without this, a browser can keep old scripts after an update and the page breaks.
    for path in ["/", "/js/main.js", "/style.css"]:
        assert client.get(path).headers["cache-control"] == "no-cache", path
    assert stranger.get("/login.html").headers["cache-control"] == "no-cache"


def test_pages_and_data_need_a_sign_in(stranger, folders):
    tmp_path, _ = folders
    (tmp_path / "events" / "photos" / "a.jpg").write_bytes(b"photo")

    home = stranger.get("/", follow_redirects=False)

    assert home.status_code == 303
    assert home.headers["location"] == "/login.html"
    assert stranger.get("/api/events").status_code == 401
    assert stranger.get("/photos/a.jpg", follow_redirects=False).status_code == 303


def test_sign_in_page_and_its_files_are_open_to_all(stranger):
    files = [path for path in OPEN_TO_ALL if not path.startswith("/api/")]

    for path in files:
        assert stranger.get(path).status_code == 200, path

    session = stranger.get("/api/session").json()["data"]
    assert session == {"user": None, "first_time": True}


def test_first_sign_in_can_be_made_only_once(client):
    second = {"name": "Ravi", "email": "ravi@ceat.test", "password": "another-password"}

    response = client.post("/api/first-user", json=second)

    assert response.status_code == 409
    session = client.get("/api/session").json()["data"]
    assert session["user"] == {"email": "asha@ceat.test", "name": "Asha", "role": "admin"}
    assert session["first_time"] is False


@pytest.mark.parametrize(
    "changes",
    [{"email": "not-an-email"}, {"password": "short"}, {"name": "   "}],
    ids=["bad-email", "short-password", "blank-name"],
)
def test_first_sign_in_needs_good_details(stranger, changes):
    assert stranger.post("/api/first-user", json=USER | changes).status_code == 422


def test_password_is_saved_scrambled(client, folders):
    tmp_path, _ = folders

    saved = (tmp_path / "users.json").read_text()

    assert USER["password"] not in saved
    assert set(json.loads(saved)["asha@ceat.test"]) == {"name", "salt", "password", "role"}


def test_right_password_signs_in_and_wrong_one_does_not(client):
    assert sign_in(client, "wrong-password").status_code == 401
    assert sign_in(client, USER["password"]).json()["data"] == {"name": "Asha"}


def test_too_many_wrong_passwords_must_wait(client):
    for _ in range(auth.WRONG_TRIES):
        sign_in(client, "wrong-password")

    response = sign_in(client, USER["password"])

    assert response.status_code == 429


def test_sign_out_ends_the_session(client):
    assert client.post("/api/logout").status_code == 204
    assert client.get("/api/events").status_code == 401


def test_camera_list_leaves_out_the_camera_address(client, folders):
    tmp_path, _ = folders
    (tmp_path / "zones.json").write_text(json.dumps({"mixer_1": [ZONE]}))

    cameras = client.get("/api/cameras").json()["data"]

    assert cameras[0] == {
        "name": "mixer_1",
        "area": "Mixing",
        "checks": ["fire", "ppe"],
        "zones": [ZONE],
        "floor_points": [],
        "floor_error": None,
        "exit_zones": [],
        "clear_photo_time": None,
    }
    assert cameras[1]["zones"] == []
    assert all("source" not in camera for camera in cameras)


def test_camera_list_says_how_well_a_floor_map_fits(client, folders):
    tmp_path, _ = folders
    (tmp_path / "floor_maps.json").write_text(json.dumps({"dock_1": FLOOR_POINTS}))

    dock = client.get("/api/cameras").json()["data"][2]

    assert dock["floor_points"] == FLOOR_POINTS
    assert dock["floor_error"] == 0


def test_snapshot_gives_a_jpeg_picture(client):
    response = client.get("/api/cameras/mixer_1/snapshot")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content[:2] == b"\xff\xd8"  # every JPEG file starts with these bytes


def test_snapshot_of_unknown_camera_is_not_found(client):
    assert client.get("/api/cameras/nobody/snapshot").status_code == 404


def test_snapshot_of_a_camera_with_no_picture_says_so(client):
    response = client.get("/api/cameras/press_4/snapshot")

    assert response.status_code == 503


def test_saving_zones_writes_the_file_and_keeps_other_cameras(client, folders):
    tmp_path, _ = folders
    (tmp_path / "zones.json").write_text(json.dumps({"press_4": [ZONE]}))

    response = client.put("/api/cameras/mixer_1/zones", json=[ZONE])

    assert response.status_code == 200
    saved = json.loads((tmp_path / "zones.json").read_text())
    assert saved == {"press_4": [ZONE], "mixer_1": [ZONE]}


@pytest.mark.parametrize(
    "zone",
    [
        {"name": "Too few points", "points": [[0.1, 0.1], [0.5, 0.1]]},
        {"name": "Off the picture", "points": [[0.1, 0.1], [1.5, 0.1], [0.5, 0.6]]},
        {"name": "../../etc", "points": ZONE["points"]},
        {"name": "", "points": ZONE["points"]},
    ],
    ids=["too-few-points", "off-the-picture", "unsafe-name", "empty-name"],
)
def test_saving_bad_zones_is_refused(client, zone):
    assert client.put("/api/cameras/mixer_1/zones", json=[zone]).status_code == 422


def test_saving_two_zones_with_one_name_is_refused(client):
    response = client.put("/api/cameras/mixer_1/zones", json=[ZONE, ZONE])

    assert response.status_code == 422
    assert "same name" in response.json()["detail"]


def test_saving_zones_for_unknown_camera_is_not_found(client):
    assert client.put("/api/cameras/nobody/zones", json=[ZONE]).status_code == 404


def test_zones_are_only_for_check_2_cameras(client):
    assert client.put("/api/cameras/dock_1/zones", json=[ZONE]).status_code == 404


EXIT_ZONE = {"name": "Exit 1", "points": [[0.2, 0.2], [0.6, 0.2], [0.6, 0.8], [0.2, 0.8]]}


def test_saving_exit_zones_writes_their_own_file(client, folders):
    tmp_path, _ = folders

    response = client.put("/api/cameras/dock_1/exit-zones", json=[EXIT_ZONE])

    assert response.status_code == 200
    assert json.loads((tmp_path / "exit_zones.json").read_text()) == {"dock_1": [EXIT_ZONE]}
    assert not (tmp_path / "zones.json").exists()
    assert client.get("/api/cameras").json()["data"][2]["exit_zones"] == [EXIT_ZONE]


def test_saving_bad_exit_zones_is_refused(client):
    bad_name = {"name": "../x", "points": EXIT_ZONE["points"]}

    assert client.put("/api/cameras/dock_1/exit-zones", json=[bad_name]).status_code == 422
    response = client.put("/api/cameras/dock_1/exit-zones", json=[EXIT_ZONE, EXIT_ZONE])
    assert "same name" in response.json()["detail"]


def test_exit_zones_are_only_for_check_4_cameras(client):
    assert client.put("/api/cameras/mixer_1/exit-zones", json=[EXIT_ZONE]).status_code == 404


def test_taking_a_clear_photo_saves_it_and_shows_when(client, folders):
    tmp_path, _ = folders

    response = client.post("/api/cameras/dock_1/clear-photo")

    assert response.status_code == 200
    taken = response.json()["data"]["clear_photo_time"]
    assert abs(datetime.fromisoformat(taken) - datetime.now()) < timedelta(seconds=5)
    assert (tmp_path / "clear_photos" / "dock_1.jpg").exists()
    assert client.get("/api/cameras").json()["data"][2]["clear_photo_time"] == taken

    photo = client.get("/api/cameras/dock_1/clear-photo")
    assert photo.headers["content-type"] == "image/jpeg"
    assert photo.headers["cache-control"] == "no-store"
    assert photo.content[:2] == b"\xff\xd8"


def test_no_clear_photo_yet_is_not_found(client):
    response = client.get("/api/cameras/dock_1/clear-photo")

    assert response.status_code == 404
    assert "no clear photo" in response.json()["detail"]


def test_a_clear_photo_needs_a_picture_from_the_camera(client, folders):
    tmp_path, _ = folders

    assert client.post("/api/cameras/press_4/clear-photo").status_code == 503
    assert not (tmp_path / "clear_photos").exists()


def test_clear_photos_are_only_for_check_4_cameras(client):
    assert client.post("/api/cameras/mixer_1/clear-photo").status_code == 404
    assert client.get("/api/cameras/mixer_1/clear-photo").status_code == 404


def test_saving_a_floor_map_writes_the_file_and_says_how_well_it_fits(client, folders):
    tmp_path, _ = folders
    typo = FLOOR_POINTS[:5] + [{"picture": [0.5, 0.5], "floor": [3, 7]}]  # 10 typed as 7

    response = client.put("/api/cameras/dock_1/floor-map", json=typo)

    assert response.status_code == 200
    assert response.json()["data"]["floor_points"] == typo
    assert response.json()["data"]["floor_error"] > 1
    assert json.loads((tmp_path / "floor_maps.json").read_text()) == {"dock_1": typo}


def test_saving_no_points_removes_the_floor_map(client, folders):
    tmp_path, _ = folders
    client.put("/api/cameras/dock_1/floor-map", json=FLOOR_POINTS)

    response = client.put("/api/cameras/dock_1/floor-map", json=[])

    assert response.json()["data"] == {"floor_points": [], "floor_error": None}
    assert json.loads((tmp_path / "floor_maps.json").read_text()) == {"dock_1": []}


SWAPPED = [
    FLOOR_POINTS[0] | {"floor": [6, 0]},
    FLOOR_POINTS[1] | {"floor": [0, 0]},
    *FLOOR_POINTS[2:4],
]


@pytest.mark.parametrize(
    "points, message",
    [(FLOOR_POINTS[:3], "at least 4"), (SWAPPED, "do not fit")],
    ids=["too-few-points", "swapped-floor-numbers"],
)
def test_floor_points_that_cannot_make_a_map_are_refused(client, folders, points, message):
    tmp_path, _ = folders

    response = client.put("/api/cameras/dock_1/floor-map", json=points)

    assert response.status_code == 422
    assert message in response.json()["detail"]
    assert not (tmp_path / "floor_maps.json").exists()


@pytest.mark.parametrize(
    "point",
    [
        {"picture": [1.5, 0.5], "floor": [0, 0]},
        {"picture": [0.5, 0.5], "floor": [0, 5000]},
        {"picture": [0.5, 0.5]},
    ],
    ids=["off-the-picture", "too-far", "no-floor-numbers"],
)
def test_bad_floor_points_are_refused(client, point):
    response = client.put("/api/cameras/dock_1/floor-map", json=FLOOR_POINTS[:3] + [point])

    assert response.status_code == 422


def test_floor_maps_are_only_for_check_3_cameras(client):
    assert client.put("/api/cameras/mixer_1/floor-map", json=FLOOR_POINTS).status_code == 404
    assert client.put("/api/cameras/nobody/floor-map", json=FLOOR_POINTS).status_code == 404


def test_events_come_newest_first_with_kind_and_photo_link(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    write_events(
        tmp_path / "events",
        [
            [at(today, 8), "mixer_1", "Mixing", "smoke", "0.81", "events/photos/a.jpg"],
            [at(today, 9), "mixer_1", "Mixing", "no helmet", "0.90", "events/photos/b.jpg"],
            [at(today, 10), "press_4", "Curing", "in restricted area: Press 4", "0.75", ""],
        ],
    )

    events = client.get("/api/events?limit=2").json()["data"]

    assert [event["kind"] for event in events] == ["zone", "ppe"]
    assert events[0]["photo_url"] is None
    assert events[1]["photo_url"] == "/photos/b.jpg"


def test_events_of_some_kinds_only(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    write_events(
        tmp_path / "events",
        [
            [at(today, 8), "mixer_1", "Mixing", "smoke", "0.81", ""],
            [at(today, 9), "mixer_1", "Mixing", "no helmet", "0.90", ""],
            [at(today, 10), "dock_1", "Warehouse", "near-miss: 1.4 m", "0.88", ""],
            [at(today, 11), "press_4", "Curing", "in restricted area: Press 4", "0.75", ""],
            [at(today, 12), "dock_1", "Warehouse", "blocked: Exit 1", "0.62", ""],
        ],
    )

    both = client.get("/api/events?kind=ppe&kind=zone").json()["data"]
    forklift = client.get("/api/events?kind=forklift").json()["data"]
    exits = client.get("/api/events?kind=exit").json()["data"]

    assert [event["label"] for event in both] == ["in restricted area: Press 4", "no helmet"]
    assert [(event["label"], event["kind"]) for event in forklift] == [
        ("near-miss: 1.4 m", "forklift")
    ]
    assert [(event["label"], event["kind"]) for event in exits] == [("blocked: Exit 1", "exit")]


def test_unknown_kind_is_refused(client):
    assert client.get("/api/events?kind=rain").status_code == 422


def test_events_with_no_file_yet_is_an_empty_list(client):
    assert client.get("/api/events").json()["data"] == []


def test_summary_counts_today_and_yesterday(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    yesterday = today - timedelta(days=1)
    write_events(
        tmp_path / "events",
        [
            [at(yesterday, 9), "mixer_1", "Mixing", "fire", "0.9", ""],
            [at(today, 7), "mixer_1", "Mixing", "smoke", "0.9", ""],
            [at(today, 7), "mixer_1", "Mixing", "no vest", "0.9", ""],
            [at(today, 7), "press_4", "Curing", "in restricted area: Press 4", "0.9", ""],
            [at(today, 9), "dock_1", "Warehouse", "near-miss: 1.4 m", "0.9", ""],
            [at(today, 10), "dock_1", "Warehouse", "blocked: Exit 1", "0.6", ""],
        ],
    )

    summary = client.get("/api/summary").json()["data"]

    today_counts = {"all": 5, "fire": 1, "ppe": 1, "zone": 1, "forklift": 1, "exit": 1}
    assert summary["today"] == today_counts
    yesterday_counts = {"all": 1, "fire": 1, "ppe": 0, "zone": 0, "forklift": 0, "exit": 0}
    assert summary["yesterday"] == yesterday_counts
    assert summary["today_by_hour"]["exit"][10] == 1
    assert summary["today_by_hour"]["fire"][7] == 1
    assert sum(summary["today_by_hour"]["fire"]) == 1
    assert summary["today_by_hour"]["forklift"][9] == 1
    assert summary["areas"] == [
        {"name": "Mixing", "cameras": 1, "today": 2},
        {"name": "Curing", "cameras": 1, "today": 1},
        {"name": "Warehouse", "cameras": 1, "today": 2},
    ]
    mixer = summary["cameras"][0]
    assert mixer["name"] == "mixer_1"
    assert mixer["area"] == "Mixing"
    assert mixer["type"] == "file"
    assert mixer["checks"] == ["fire", "ppe"]
    assert mixer["today"] == {"all": 2, "fire": 1, "ppe": 1, "zone": 0, "forklift": 0, "exit": 0}
    assert "source" not in mixer
    assert [camera["name"] for camera in summary["cameras"]] == ["mixer_1", "press_4", "dock_1"]


def test_summary_gives_each_camera_its_labels_hours_and_reviews(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    store = write_events(
        tmp_path / "events",
        [
            [at(today - timedelta(days=1), 9), "mixer_1", "Mixing", "fire", "0.9", ""],
            [at(today, 7), "mixer_1", "Mixing", "smoke", "0.9", ""],
            [at(today, 8), "mixer_1", "Mixing", "no vest", "0.9", ""],
            [at(today, 9), "mixer_1", "Mixing", "smoke", "0.8", ""],
        ],
    )
    store.set_review(3, "confirmed", "Asha", datetime.now())

    mixer = client.get("/api/summary").json()["data"]["cameras"][0]

    # Only today's alerts, the most frequent label first.
    assert mixer["labels"] == [
        {"label": "smoke", "kind": "fire", "count": 2, "latest": at(today, 9)},
        {"label": "no vest", "kind": "ppe", "count": 1, "latest": at(today, 8)},
    ]
    assert mixer["by_hour"]["fire"][7] == 1
    assert mixer["by_hour"]["fire"][9] == 1
    assert sum(mixer["by_hour"]["fire"]) == 2
    # Today's alerts nobody has marked as confirmed or false alarm yet.
    assert mixer["waiting"] == 2


def test_summary_counts_today_by_shift(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    write_events(
        tmp_path / "events",
        [
            [at(today, 3), "mixer_1", "Mixing", "no vest", "0.9", ""],  # still shift C
            [at(today, 7), "mixer_1", "Mixing", "no vest", "0.9", ""],
            [at(today, 15), "mixer_1", "Mixing", "smoke", "0.9", ""],
            [at(today, 23), "press_4", "Curing", "in restricted area: Press 4", "0.9", ""],
            [at(today - timedelta(days=1), 7), "mixer_1", "Mixing", "no vest", "0.9", ""],
        ],
    )

    summary = client.get("/api/summary").json()["data"]

    assert summary["shifts"] == [
        {"name": "A", "start": "06:00"},
        {"name": "B", "start": "14:00"},
        {"name": "C", "start": "22:00"},
    ]
    assert summary["today_by_shift"]["ppe"] == [1, 0, 1]
    assert summary["today_by_shift"]["fire"] == [0, 1, 0]
    assert summary["today_by_shift"]["zone"] == [0, 0, 1]
    assert summary["today_by_shift"]["exit"] == [0, 0, 0]


def test_summary_counts_the_last_7_days(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    write_events(
        tmp_path / "events",
        [
            [at(today - timedelta(days=7), 9), "mixer_1", "Mixing", "fire", "0.9", ""],
            [at(today - timedelta(days=6), 9), "mixer_1", "Mixing", "fire", "0.9", ""],
            [at(today, 7), "mixer_1", "Mixing", "smoke", "0.9", ""],
            [at(today, 8), "press_4", "Curing", "no vest", "0.9", ""],
        ],
    )

    days = client.get("/api/summary").json()["data"]["last_7_days"]
    mixing = client.get("/api/summary?area=Mixing").json()["data"]["last_7_days"]

    assert [day["day"] for day in days][0] == (today - timedelta(days=6)).isoformat()
    assert [day["day"] for day in days][-1] == today.isoformat()
    assert [day["count"] for day in days] == [1, 0, 0, 0, 0, 0, 2]
    assert [day["count"] for day in mixing] == [1, 0, 0, 0, 0, 0, 1]


def test_summary_and_events_for_one_area(client, folders):
    tmp_path, _ = folders
    today = datetime.now().date()
    write_events(
        tmp_path / "events",
        [
            [at(today, 7), "mixer_1", "Mixing", "smoke", "0.9", ""],
            [at(today, 8), "press_4", "Curing", "no gloves", "0.9", ""],
        ],
    )

    summary = client.get("/api/summary?area=Curing").json()["data"]
    events = client.get("/api/events?area=Curing").json()["data"]

    assert summary["today"] == {"all": 1, "fire": 0, "ppe": 1, "zone": 0, "forklift": 0, "exit": 0}
    assert summary["areas"] == [
        {"name": "Mixing", "cameras": 1, "today": 1},
        {"name": "Curing", "cameras": 1, "today": 1},
        {"name": "Warehouse", "cameras": 1, "today": 0},
    ]
    # Only the cameras of the chosen area get a card.
    assert [camera["name"] for camera in summary["cameras"]] == ["press_4"]
    assert [event["camera"] for event in events] == ["press_4"]


def test_unknown_area_is_not_found(client):
    assert client.get("/api/summary?area=Nowhere").status_code == 404
    assert client.get("/api/events?area=Nowhere").status_code == 404


def test_alert_photos_are_served(client, folders):
    tmp_path, _ = folders
    (tmp_path / "events" / "photos" / "a.jpg").write_bytes(b"photo")

    assert client.get("/photos/a.jpg").content == b"photo"


def test_every_id_on_the_page_is_used_once(client):
    # Two parts with the same id make a script change the wrong one.
    ids = re.findall(r'\sid="([^"]+)"', client.get("/").text)

    assert [name for name in set(ids) if ids.count(name) > 1] == []
