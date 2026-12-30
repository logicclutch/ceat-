from safety.exit_page import NEEDS_SETUP


def test_a_replay_waits_until_the_keeper_makes_it(client):
    response = client.get("/api/replays/mixer_1")

    assert response.json() == {"data": {"state": "waiting"}}
    assert client.get("/api/replays/mixer_1/video.mp4").status_code == 404


def test_the_page_gets_the_video_and_the_boxes(client):
    client.app.state.replays.update()

    state = client.get("/api/replays/mixer_1").json()["data"]
    assert state["state"] == "ready"
    assert state["boxes"] == ["fire", "ppe"]
    assert state["version"] == client.app.state.replays.ready_folder("mixer_1").name

    video = client.get("/api/replays/mixer_1/video.mp4")
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.headers["cache-control"] == "no-cache"

    boxes = client.get("/api/replays/mixer_1/fire.json").json()
    assert len(boxes["looks"]) == 2  # 3 frames at 10 a second: looks at 0 and 0.2 seconds
    people = client.get("/api/replays/mixer_1/ppe.json").json()
    assert people["looks"][0]["boxes"][0]["label"] == "person"


def test_the_ppe_boxes_say_what_each_person_is_missing(client):
    client.app.state.replays.update()

    people = client.get("/api/replays/mixer_1/ppe.json")

    assert people.headers["cache-control"] == "no-cache"
    found = people.json()
    assert found["required"] == ["helmet", "vest"]  # the Mixing area's list
    assert found["looks"][0]["boxes"][0]["missing"] == ["helmet", "vest"]


def test_only_the_checks_with_boxes_have_a_boxes_file(client):
    client.app.state.replays.update()

    assert client.get("/api/replays/mixer_1/exit.json").status_code == 404


def test_the_video_can_be_played_from_the_middle(client):
    client.app.state.replays.update()

    part = client.get("/api/replays/mixer_1/video.mp4", headers={"Range": "bytes=0-99"})

    assert part.status_code == 206
    assert len(part.content) == 100


def test_a_camera_gets_boxes_only_for_its_own_checks(client):
    client.app.state.replays.update()

    assert client.get("/api/replays/dock_1").json()["data"]["boxes"] == ["forklift", "exit"]
    assert client.get("/api/replays/dock_1/fire.json").status_code == 404


def test_the_exit_page_says_when_a_camera_needs_a_zone_and_a_clear_photo(client):
    client.app.state.replays.update()

    found = client.get("/api/replays/dock_1/exit.json").json()

    assert found == {"looks": [], "problem": NEEDS_SETUP}


def test_the_exit_page_shows_each_zone_once_set_up(client):
    client.app.state.replays.update()
    zone = {"name": "Door A", "points": [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]}
    client.put("/api/cameras/dock_1/exit-zones", json=[zone])
    client.post("/api/cameras/dock_1/clear-photo")

    found = client.get("/api/replays/dock_1/exit.json").json()

    assert len(found["looks"]) == 2  # 3 frames at 10 a second: looks at 0 and 0.2 seconds
    assert found["looks"][0]["zones"][0]["name"] == "Door A"
    assert client.get("/api/replays/dock_1/exit.json").json() == found  # kept, not redone


def test_the_ppe_boxes_say_who_is_in_a_no_go_zone(client):
    client.app.state.replays.update()
    everywhere = {"name": "Press 4", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}
    client.put("/api/cameras/mixer_1/zones", json=[everywhere])

    found = client.get("/api/replays/mixer_1/ppe.json").json()

    assert found["zones"] == [everywhere]
    assert found["looks"][0]["boxes"][0]["zones"] == ["Press 4"]


def test_the_forklift_boxes_say_who_is_near_a_forklift(client):
    client.app.state.replays.update()

    found = client.get("/api/replays/dock_1/forklift.json").json()

    person = found["looks"][0]["boxes"][0]
    assert person["label"] == "person"
    assert person["near"] is False  # the fake model sees no forklift


def test_a_missing_video_file_is_explained(client):
    client.app.state.replays.update()

    state = client.get("/api/replays/press_4").json()["data"]

    assert state == {"state": "failed", "text": "The video file is missing."}


def test_a_live_camera_has_no_replay(client):
    saved = client.put(
        "/api/camera-list/mixer_1",
        json={"name": "mixer_1", "area": "Mixing", "type": "rtsp",
              "source": "rtsp://admin:secret@10.0.0.5/live", "checks": ["fire"]},
    )
    assert saved.status_code == 200

    assert client.get("/api/replays/mixer_1").json() == {"data": {"state": "live"}}


def test_an_unknown_camera_is_not_found(client):
    assert client.get("/api/replays/gate_9").status_code == 404
    assert client.get("/api/replays/gate_9/video.mp4").status_code == 404


def test_replays_need_a_sign_in(stranger):
    assert stranger.get("/api/replays/mixer_1").status_code == 401
    assert stranger.get("/api/replays/mixer_1/video.mp4").status_code == 401


def test_a_live_camera_shows_its_newest_picture(client, monkeypatch):
    client.put(
        "/api/camera-list/mixer_1",
        json={"name": "mixer_1", "area": "Mixing", "type": "rtsp",
              "source": "rtsp://admin:secret@10.0.0.5/live", "checks": ["fire"]},
    )
    asked = []

    def newest(camera):
        asked.append(camera)
        return {"state": "connecting"}

    monkeypatch.setattr(client.app.state.live, "newest", newest)
    response = client.get("/api/live/mixer_1")

    assert response.json() == {"data": {"state": "connecting"}}
    assert response.headers["cache-control"] == "no-store"
    assert asked[0]["source"] == "rtsp://admin:secret@10.0.0.5/live"


def test_a_live_camera_says_what_each_person_is_missing(client, monkeypatch):
    client.put(
        "/api/camera-list/mixer_1",
        json={"name": "mixer_1", "area": "Curing", "type": "rtsp",
              "source": "rtsp://10.0.0.5/live", "checks": ["ppe"]},
    )
    person = {"label": "person", "score": 0.9, "box": [0, 0, 10, 40]}
    head = {"label": "head", "score": 0.9, "box": [2, 0, 8, 6]}
    ppe = {"width": 64, "height": 48, "seconds": 1.0,
           "looks": [{"time": 0, "boxes": [person, head]}]}
    shown = {"state": "live", "picture": "data:", "found": {"ppe": ppe}}
    monkeypatch.setattr(client.app.state.live, "newest", lambda camera: shown)

    found = client.get("/api/live/mixer_1").json()["data"]["found"]["ppe"]

    assert found["required"] == ["helmet"]  # the Curing area's list
    assert found["looks"][0]["boxes"][0]["missing"] == ["helmet"]


def test_a_video_file_camera_has_no_live_view(client):
    response = client.get("/api/live/mixer_1")

    assert response.status_code == 409
    assert response.json()["detail"] == "This camera plays a video file, so it has a replay."


def test_an_unknown_camera_has_no_live_view(client):
    assert client.get("/api/live/gate_9").status_code == 404


def test_live_views_need_a_sign_in(stranger):
    assert stranger.get("/api/live/mixer_1").status_code == 401
