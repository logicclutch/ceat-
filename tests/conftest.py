"""Fixtures for the web page tests. pytest finds them here by itself."""

import pytest
from fastapi.testclient import TestClient

from safety import auth
from safety.camera_list import save_cameras
from safety.shifts import make_shifts
from safety.web import create_app
from tests.helpers import LABELS, USER, empty_rows, make_fake_model, make_video


@pytest.fixture(autouse=True)
def quick_scramble(monkeypatch):
    # The real number of rounds takes about half a second per password. Too slow for tests.
    monkeypatch.setattr(auth, "SCRAMBLE_ROUNDS", 1000)


@pytest.fixture
def folders(tmp_path):
    video = make_video(tmp_path / "mixer.avi", frame_count=3, frame_rate=10)
    save_cameras(
        tmp_path / "cameras.json",
        [
            {"name": "mixer_1", "area": "Mixing", "source": video, "checks": ["fire", "ppe"]},
            {
                "name": "press_4",
                "area": "Curing",
                "source": str(tmp_path / "missing.mp4"),
                "checks": ["ppe", "exit"],
            },
            {
                "name": "dock_1",
                "area": "Warehouse",
                "source": video,
                "checks": ["forklift", "exit"],
            },
        ],
    )
    settings = {
        "zones": {"path": str(tmp_path / "zones.json")},
        "floor_maps": {"path": str(tmp_path / "floor_maps.json")},
        "exit_zones": {"path": str(tmp_path / "exit_zones.json")},
        "clear_photos": {"folder": str(tmp_path / "clear_photos")},
        "events": {"folder": str(tmp_path / "events")},
        "login": {"users": str(tmp_path / "users.json")},
        "shifts": make_shifts([
            {"name": "A", "start": "06:00"},
            {"name": "B", "start": "14:00"},
            {"name": "C", "start": "22:00"},
        ]),
        "cameras": {"path": str(tmp_path / "cameras.json")},
        "ppe_areas": ["Mixing", "Curing"],
        "fire": {"model": fake_fire_model(tmp_path), "rules": FIRE_RULES},
        "ppe": {
            "model": fake_ppe_model(tmp_path),
            "areas": {"Mixing": ["helmet", "vest"], "Curing": ["helmet"]},
            # The fake model's person is small.
            "rules": {"min_person_height": 1, "track_max_move": 0.6, "track_forget_after": 6},
        },
        "forklift": {"model": fake_forklift_model(tmp_path)},
        "exit": {"model": fake_forklift_model(tmp_path), "rules": EXIT_RULES},
        "replays": {"folder": str(tmp_path / "events" / "replays")},
        # Empty until a test writes tracks.json there, so tests never read the real demo.
        "sim3d_folder": str(tmp_path / "sim3d"),
    }
    return tmp_path, settings


FIRE_RULES = {
    "checks_per_second": 2,
    "window": 5,
    "needed_hits": 4,
    "smoke_min_growth": 0.8,
    "cooldown_minutes": 5,
}


EXIT_RULES = {
    "picture_width": 64,
    "changed_below": 0.5,
    "blocked_part": 0.3,
    "min_visible": 0.5,
    "whole_view_limit": 0.6,
}


def fake_fire_model(folder) -> dict:
    """The [model] settings of a fake fire model that sees smoke in every frame."""
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]
    path = make_fake_model(folder / "fire_model.onnx", rows)
    return {"path": path, "labels": LABELS, "min_score": 0.5}


def fake_ppe_model(folder) -> dict:
    """The [model] settings of a fake PPE model that sees a person in every frame.

    The person's box is (8, 8, 16, 16). Their bare head is a small box at its top,
    centred at (12, 9). -1.3863 is log(0.25): the box is a quarter of a cell.
    """
    labels = ["person", "head", "helmet", "safety-vest"]
    rows = empty_rows(len(labels))
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.9, 0.0, 0.0, 0.0]
    rows[0] = [1.5, 1.125, -1.3863, -1.3863, 0.9, 0.0, 0.9, 0.0, 0.0]
    path = make_fake_model(folder / "ppe_model.onnx", rows)
    return {"path": path, "labels": labels, "min_score": 0.5}


def fake_forklift_model(folder) -> dict:
    """The [model] settings of a fake forklift model that sees a person in every frame."""
    labels = ["forklift", "person"]
    rows = empty_rows(len(labels))
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9]
    path = make_fake_model(folder / "forklift_model.onnx", rows)
    return {"path": path, "labels": labels, "min_score": 0.5}


@pytest.fixture
def stranger(folders):
    """Someone who has not signed in."""
    _, settings = folders
    return TestClient(create_app(settings))


@pytest.fixture
def client(stranger):
    """The first person to open the page, signed in."""
    assert stranger.post("/api/first-user", json=USER).status_code == 201
    return stranger
