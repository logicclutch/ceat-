"""The 3D tracking page's routes: they hand over tracks.json and the 3 videos."""

import json

import pytest

TRACKS = {
    "simulated": True,
    "length_seconds": 2.0,
    "steps_per_second": 1,
    "layout": {"hall": [30.0, 20.0], "cameras": []},
    "videos": {"Sim hall NW": "sim_hall_nw.mp4", "Sim hall S": "sim_hall_s.mp4"},
    "steps": [],
    "alerts": [{"second": 1.0, "kind": "zone", "who": "Ravi"}],
}


@pytest.fixture
def sim3d(folders):
    """The simulation folder with tracks.json and only the NW video made."""
    tmp_path, _ = folders
    folder = tmp_path / "sim3d"
    folder.mkdir()
    (folder / "tracks.json").write_text(json.dumps(TRACKS))
    (folder / "sim_hall_nw.mp4").write_bytes(b"not really a video")
    return folder


def test_tracks_need_a_sign_in(stranger, sim3d):
    assert stranger.get("/api/sim3d").status_code == 401


def test_tracks_say_which_videos_are_ready(client, sim3d):
    response = client.get("/api/sim3d")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["alerts"] == TRACKS["alerts"]
    assert data["ready"] == {"Sim hall NW": True, "Sim hall S": False}


def test_no_simulation_yet_says_how_to_make_one(client):
    response = client.get("/api/sim3d")
    assert response.status_code == 404
    assert "render.py" in response.json()["detail"]


def test_broken_tracks_file_is_reported(client, sim3d):
    (sim3d / "tracks.json").write_text("{not json")
    assert client.get("/api/sim3d").status_code == 503


def test_a_made_video_is_served(client, sim3d):
    response = client.get("/api/sim3d/videos/sim_hall_nw.mp4")
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == b"not really a video"


def test_a_video_still_being_made_is_not_found(client, sim3d):
    assert client.get("/api/sim3d/videos/sim_hall_s.mp4").status_code == 404


@pytest.mark.parametrize("name", ["tracks.json", "other.mp4", "..%2Ftracks.json"])
def test_only_named_videos_are_served(client, sim3d, name):
    assert client.get(f"/api/sim3d/videos/{name}").status_code == 404
