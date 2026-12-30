"""Web routes for the Camera grid page: every camera's newest picture."""

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Response

from safety.camera_grid import GridViews
from safety.camera_list import CameraList

NO_STORE = {"Cache-Control": "no-store"}  # always the newest picture, never an old one


def grid_routes(cameras: CameraList, views: GridViews, find_camera: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/api/grid")
    def grid() -> dict:
        """The cameras in the order of the Cameras page. Sources stay hidden."""
        return {"data": [{"name": c["name"], "area": c["area"]} for c in cameras.all()]}

    @router.get("/api/grid/{name}/picture")
    def picture(name: str) -> Response:
        state, jpeg = views.picture(find_camera(name))
        if jpeg is None:
            text = "Still connecting." if state == "connecting" else "Could not read this camera."
            raise HTTPException(503, text, headers={"X-Grid-State": state})
        return Response(jpeg, media_type="image/jpeg", headers=NO_STORE)

    return router
