import json
import os
import stat
from datetime import date
from pathlib import Path

import pytest

from safety import web_cameras
from safety.camera_list import load_cameras
from safety.clear_photos import clear_photo_path, save_clear_photo
from tests.helpers import at, floor_picture, make_video, write_events

RTSP = "rtsp://admin:secret@10.0.0.5:554/stream1"
HIDDEN_RTSP = "rtsp://admin:****@10.0.0.5:554/stream1"
STORE = {
    "name": "store_2",
    "area": "Rubber store",
    "type": "rtsp",
    "source": RTSP,
    "checks": ["fire"],
}
ZONE = {"name": "Rollers", "points": [[0, 0], [1, 0], [1, 1]]}


def saved_cameras(folders) -> list[dict]:
    _, settings = folders
    return load_cameras(Path(settings["cameras"]["path"]))


def saved_names(folders) -> list[str]:
    return [camera["name"] for camera in saved_cameras(folders)]


def test_the_list_shows_each_camera_with_its_type(client):
    data = client.get("/api/camera-list").json()["data"]

    assert [(camera["name"], camera["type"]) for camera in data["cameras"]] == [
        ("mixer_1", "file"),
        ("press_4", "file"),
        ("dock_1", "file"),
    ]
    assert data["ppe_areas"] == ["Mixing", "Curing"]


def test_adding_an_rtsp_camera_saves_it_and_hides_the_password(client, folders):
    response = client.post("/api/camera-list", json=STORE)

    assert response.status_code == 201
    assert response.json()["data"]["source"] == HIDDEN_RTSP
    assert saved_cameras(folders)[-1] == {
        "name": "store_2",
        "area": "Rubber store",
        "source": RTSP,
        "checks": ["fire"],
    }
    listed = client.get("/api/camera-list").text
    assert HIDDEN_RTSP in listed
    assert "secret" not in listed


def test_the_saved_camera_list_stays_private(client, folders):
    client.post("/api/camera-list", json=STORE)

    _, settings = folders
    mode = os.stat(settings["cameras"]["path"]).st_mode
    assert stat.S_IMODE(mode) == 0o600


def test_adding_a_video_file_saves_its_full_path(client, folders, tmp_path):
    video = make_video(tmp_path / "store.avi", frame_count=3, frame_rate=10)
    # Finder's "Copy as Pathname" can add quotes.
    camera = {**STORE, "type": "file", "source": f"'{video}'"}

    response = client.post("/api/camera-list", json=camera)

    assert response.status_code == 201
    assert saved_cameras(folders)[-1]["source"] == str(Path(video).resolve())


def test_a_new_camera_shows_on_the_other_pages_at_once(client):
    client.post("/api/camera-list", json={**STORE, "checks": ["ppe"], "area": "Mixing"})

    names = [camera["name"] for camera in client.get("/api/cameras").json()["data"]]
    assert names == ["mixer_1", "press_4", "dock_1", "store_2"]
    assert client.put("/api/cameras/store_2/zones", json=[ZONE]).status_code == 200


def test_a_taken_name_is_refused(client, folders):
    response = client.post("/api/camera-list", json={**STORE, "name": "mixer_1"})

    assert response.status_code == 409
    assert saved_names(folders) == ["mixer_1", "press_4", "dock_1"]


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"name": ""}, "Type a camera name"),
        ({"area": "Store/2"}, "area"),
        ({"checks": []}, "tick at least one check"),
        ({"checks": ["fire", "fire"]}, "tick at least one check"),
        ({"type": "rtsp", "source": "/Users/me/store.mp4"}, "rtsp://"),
        ({"type": "file", "source": "/no/such/store.mp4"}, "No video file"),
        ({"type": "file", "source": ""}, "Type a video file path"),
        ({"checks": ["ppe"]}, "Rubber store"),
    ],
    ids=["bad-name", "bad-area", "no-checks", "check-twice", "path-as-rtsp", "missing-file",
         "no-source", "ppe-area-unknown"],
)
def test_bad_cameras_are_refused(client, folders, changes, message):
    response = client.post("/api/camera-list", json={**STORE, **changes})

    assert response.status_code == 422
    assert message in response.json()["detail"]
    assert saved_names(folders) == ["mixer_1", "press_4", "dock_1"]


def test_an_unknown_check_or_type_is_refused(client):
    assert client.post("/api/camera-list", json={**STORE, "checks": ["smoke"]}).status_code == 422
    assert client.post("/api/camera-list", json={**STORE, "type": "usb"}).status_code == 422


def test_messages_never_show_the_camera_address(client):
    bad = "rtsp://admin:secret@10.0.0.5/live stream"

    response = client.post("/api/camera-list", json={**STORE, "source": bad})

    assert response.status_code == 422
    assert "secret" not in response.text


def test_changing_a_camera_with_no_new_source_keeps_the_old_one(client, folders):
    old_source = saved_cameras(folders)[0]["source"]
    change = {"area": "Mixing", "type": "file", "source": "", "checks": ["fire"]}

    response = client.put("/api/camera-list/mixer_1", json=change)

    assert response.status_code == 200
    assert saved_cameras(folders)[0] == {
        "name": "mixer_1",
        "area": "Mixing",
        "source": old_source,
        "checks": ["fire"],
    }


def test_changing_a_camera_to_rtsp(client, folders):
    change = {"area": "Mixing", "type": "rtsp", "source": RTSP, "checks": ["fire", "ppe"]}

    response = client.put("/api/camera-list/mixer_1", json=change)

    assert response.json()["data"]["source"] == HIDDEN_RTSP
    assert saved_cameras(folders)[0]["source"] == RTSP


def test_changing_the_type_needs_a_new_source(client):
    change = {"area": "Mixing", "type": "rtsp", "source": "", "checks": ["fire"]}

    response = client.put("/api/camera-list/mixer_1", json=change)

    assert response.status_code == 422
    assert "Type the new" in response.json()["detail"]


def test_changing_a_camera_checks_the_ppe_area(client):
    change = {"area": "Rubber store", "type": "file", "source": "", "checks": ["ppe"]}

    assert client.put("/api/camera-list/mixer_1", json=change).status_code == 422


def test_changing_or_removing_an_unknown_camera_is_not_found(client):
    change = {"area": "Mixing", "type": "file", "source": "", "checks": ["fire"]}

    assert client.put("/api/camera-list/nobody", json=change).status_code == 404
    assert client.delete("/api/camera-list/nobody").status_code == 404


def test_removing_a_camera_also_removes_its_zones_maps_and_photo(client, folders):
    tmp_path, settings = folders
    for key in ("zones", "floor_maps", "exit_zones"):
        Path(settings[key]["path"]).write_text(json.dumps({"dock_1": [ZONE], "press_4": [ZONE]}))
    photo = clear_photo_path(Path(settings["clear_photos"]["folder"]), "dock_1")
    save_clear_photo(photo, floor_picture(48, 64))

    response = client.delete("/api/camera-list/dock_1")

    assert response.status_code == 204
    assert saved_names(folders) == ["mixer_1", "press_4"]
    for key in ("zones", "floor_maps", "exit_zones"):
        assert json.loads(Path(settings[key]["path"]).read_text()) == {"press_4": [ZONE]}
    assert not photo.exists()
    names = [camera["name"] for camera in client.get("/api/cameras").json()["data"]]
    assert names == ["mixer_1", "press_4"]


def test_renaming_a_camera_moves_its_zones_maps_photo_and_alerts(client, folders):
    tmp_path, settings = folders
    for key in ("zones", "floor_maps", "exit_zones"):
        Path(settings[key]["path"]).write_text(json.dumps({"dock_1": [ZONE], "press_4": [ZONE]}))
    folder = Path(settings["clear_photos"]["folder"])
    save_clear_photo(clear_photo_path(folder, "dock_1"), floor_picture(48, 64))
    alert = [at(date.today(), 8), "dock_1", "Warehouse", "blocked: Exit 1", "0.9", ""]
    write_events(Path(settings["events"]["folder"]), [alert])

    response = client.put("/api/camera-list/dock_1/name", json={"name": "dock_east"})

    assert response.status_code == 200
    assert response.json()["data"]["name"] == "dock_east"
    assert saved_names(folders) == ["mixer_1", "press_4", "dock_east"]
    for key in ("zones", "floor_maps", "exit_zones"):
        lists = json.loads(Path(settings[key]["path"]).read_text())
        assert lists == {"press_4": [ZONE], "dock_east": [ZONE]}
    assert not clear_photo_path(folder, "dock_1").exists()
    assert clear_photo_path(folder, "dock_east").exists()
    [event] = client.get("/api/events?limit=10").json()["data"]
    assert event["camera"] == "dock_east"


@pytest.mark.parametrize(
    ("new_name", "status", "message"),
    [
        ("press_4", 409, "already a camera called press_4"),
        ("x" * 41, 422, "at most 40"),
        ("..", 422, "web addresses"),
    ],
)
def test_a_bad_new_name_is_refused_and_nothing_moves(client, folders, new_name, status, message):
    response = client.put("/api/camera-list/dock_1/name", json={"name": new_name})

    assert response.status_code == status
    assert message in response.json()["detail"]
    assert saved_names(folders) == ["mixer_1", "press_4", "dock_1"]


def test_a_camera_can_be_renamed_to_any_name(client, folders):
    _, settings = folders
    folder = Path(settings["clear_photos"]["folder"])
    save_clear_photo(clear_photo_path(folder, "dock_1"), floor_picture(48, 64))
    new_name = "Dock East (gate 2)"

    response = client.put("/api/camera-list/dock_1/name", json={"name": new_name})

    assert response.status_code == 200
    assert saved_names(folders) == ["mixer_1", "press_4", new_name]
    assert clear_photo_path(folder, new_name).exists()
    snapshot = client.get("/api/cameras/Dock%20East%20%28gate%202%29/clear-photo")
    assert snapshot.status_code == 200


def test_renaming_a_camera_that_is_not_there(client):
    response = client.put("/api/camera-list/gate_9/name", json={"name": "gate_10"})

    assert response.status_code == 404


def test_camera_test_gives_a_picture_from_a_video_file(client, tmp_path):
    video = make_video(tmp_path / "store.avi", frame_count=3, frame_rate=10)

    response = client.post("/api/camera-test", json={"type": "file", "source": video})

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"


def test_camera_test_of_a_camera_that_does_not_answer(client, monkeypatch):
    monkeypatch.setattr(web_cameras, "grab_frame", lambda source: None)

    response = client.post("/api/camera-test", json={"type": "rtsp", "source": RTSP})

    assert response.status_code == 503
    assert "secret" not in response.text


def test_camera_test_refuses_a_bad_source(client):
    response = client.post("/api/camera-test", json={"type": "file", "source": "/no/such.mp4"})

    assert response.status_code == 422


def test_a_stranger_cannot_see_or_change_cameras(stranger, folders):
    assert stranger.get("/api/camera-list").status_code == 401
    assert stranger.post("/api/camera-list", json=STORE).status_code == 401
    assert stranger.delete("/api/camera-list/mixer_1").status_code == 401
    test = {"type": "rtsp", "source": RTSP}
    assert stranger.post("/api/camera-test", json=test).status_code == 401
    assert saved_names(folders) == ["mixer_1", "press_4", "dock_1"]
