"""Web routes for the video at the top of each check page.

A camera with a video file has a replay: its video with the boxes.
A live camera shows its newest picture instead (see live_view.py).
"""

import json
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response

from safety.camera_sources import source_type
from safety.camera_files import load_lists
from safety.check_models import BOX_CHECKS
from safety.exit_page import ExitLooks
from safety.forklift_page import mark_found as mark_forklift
from safety.live_view import LiveViews
from safety.ppe_page import mark_found
from safety.replay_keeper import ReplayKeeper

# The browser asks each time whether the file changed, because a new video
# for the camera keeps the same address.
ASK_EACH_TIME = {"Cache-Control": "no-cache"}
# A live picture is old within a second, so the browser never keeps it.
NEVER_KEEP = {"Cache-Control": "no-store"}


def replay_routes(
    keeper: ReplayKeeper,
    live: LiveViews,
    find_camera: Callable[[str], dict],
    ppe: dict,
    exits: ExitLooks,
    zones_path: Path,
) -> APIRouter:
    """`ppe` is the web settings' PPE block: each area's items and Check 2's rules.
    `zones_path` is the restricted areas file, so the PPE page can draw each camera's zones.

    `exits` works out the exit page's zones. They are not made with the replay,
    because the zones and the clear photo can change at any time.
    """
    router = APIRouter()

    def mark_ppe(camera: dict, found: dict) -> dict:
        """Say what each person is missing and which restricted area they are in.

        The camera's area and zones are read as they are now, so a change shows at once.
        """
        required = ppe["areas"].get(camera["area"], [])
        zones = load_lists(zones_path).get(camera["name"], [])
        return mark_found(found, required, ppe["rules"], zones)

    def mark_boxes(camera: dict, check: str, found: dict) -> dict:
        """Mark the people on the PPE and forklift pages. Fire boxes stay as they are."""
        if check == "ppe":
            return mark_ppe(camera, found)
        if check == "forklift":
            return mark_forklift(found)
        return found

    @router.get("/api/replays/{name}")
    def replay_state(name: str) -> dict:
        camera = find_camera(name)
        if source_type(camera["source"]) != "file":
            return {"data": {"state": "live"}}
        state = keeper.state(name)
        if state["state"] == "ready" and "exit" in camera["checks"]:
            state = {**state, "boxes": [*state["boxes"], "exit"]}
        return {"data": state}

    @router.get("/api/replays/{name}/video.mp4")
    def replay_video(name: str) -> FileResponse:
        return FileResponse(ready_file(name, "video.mp4"), media_type="video/mp4",
                            headers=ASK_EACH_TIME)

    @router.get("/api/replays/{name}/exit.json")
    def replay_exits(name: str) -> JSONResponse:
        camera = find_camera(name)
        if "exit" not in camera["checks"]:
            raise HTTPException(404, "This camera does not have the exit check ticked.")
        video = ready_file(name, "video.mp4")
        found = exits.for_camera(camera, video.parent.name)
        return JSONResponse(found, headers=ASK_EACH_TIME)

    @router.get("/api/replays/{name}/{check}.json")
    def replay_boxes(name: str, check: str) -> Response:
        if check not in BOX_CHECKS:
            raise HTTPException(404, f"The {check} check has no boxes.")
        path = ready_file(name, f"{check}.json")
        if check == "fire":
            return FileResponse(path, media_type="application/json", headers=ASK_EACH_TIME)
        found = json.loads(path.read_text())
        return JSONResponse(mark_boxes(find_camera(name), check, found), headers=ASK_EACH_TIME)

    @router.get("/api/live/{name}")
    def live_view(name: str) -> JSONResponse:
        camera = find_camera(name)
        if source_type(camera["source"]) == "file":
            raise HTTPException(409, "This camera plays a video file, so it has a replay.")
        shown = live.newest(camera)
        if "found" in shown:
            found = {check: mark_boxes(camera, check, boxes)
                     for check, boxes in shown["found"].items()}
            shown = {**shown, "found": found}
        return JSONResponse({"data": shown}, headers=NEVER_KEEP)

    def ready_file(name: str, file_name: str) -> Path:
        find_camera(name)
        folder = keeper.ready_folder(name)
        if folder is None or not (folder / file_name).exists():
            raise HTTPException(404, "The replay is not ready yet.")
        return folder / file_name

    return router
