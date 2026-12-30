"""Web routes for the 3D tracking page: the simulated hall demo.

videos/tools/sim3d/render.py writes a folder with 3 camera videos and
tracks.json (people, forklift, alerts and the hall layout). These routes
only hand those files to the page. Nothing here runs a model.
"""

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

ASK_EACH_TIME = {"Cache-Control": "no-cache"}
HOW_TO_MAKE = "No simulation yet. Run: training/.venv/bin/python videos/tools/sim3d/render.py videos/demo/sim3d"


def sim3d_routes(folder: Path) -> APIRouter:
    router = APIRouter()

    def load_tracks() -> dict:
        path = folder / "tracks.json"
        if not path.is_file():
            raise HTTPException(404, HOW_TO_MAKE)
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError as error:
            raise HTTPException(503, f"tracks.json is broken: {error}") from error

    @router.get("/api/sim3d")
    def tracks() -> JSONResponse:
        data = load_tracks()
        # Tell the page which videos are really there, so it can say what is missing.
        data["ready"] = {name: (folder / file).is_file() for name, file in data["videos"].items()}
        return JSONResponse({"data": data}, headers=ASK_EACH_TIME)

    @router.get("/api/sim3d/videos/{file}")
    def video(file: str) -> FileResponse:
        # Only the files tracks.json names, so no one can ask for any other path.
        if file not in load_tracks()["videos"].values():
            raise HTTPException(404, f"No simulated video called {file}.")
        path = folder / file
        if not path.is_file():
            raise HTTPException(404, "This video is not rendered yet.")
        return FileResponse(path, media_type="video/mp4", headers=ASK_EACH_TIME)

    return router
