"""The Cameras page on the web page: add, change and remove cameras, and try one.

Every check reads the camera list again within a few seconds, so a change
here starts or stops cameras without a restart. The page never gets a full
camera address back: a password in it is shown as ****.
"""

import threading
from collections.abc import Callable
from typing import Literal

import cv2
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from safety.camera import grab_frame
from safety.camera_list import CameraList, check_camera, load_cameras, save_cameras
from safety.camera_sources import camera_for_page, clean_source, source_type

NO_PICTURE = {
    "rtsp": "The camera did not send a picture. "
    "Check the address, user name, password and network.",
    "file": "The file is there, but it could not be read as a video.",
}


class SourceForm(BaseModel):
    type: Literal["file", "rtsp"]
    # No length limit here: a refused value is sent back in the error, and it can hold a password.
    # check_camera limits the length instead.
    source: str


class CameraChange(SourceForm):
    area: str
    checks: list[str]
    # Empty when changing a camera means: keep the source it has.
    source: str = ""


class NewCamera(CameraChange):
    name: str


class NewName(BaseModel):
    name: str


def camera_routes(
    camera_list: CameraList,
    ppe_areas: list[str],
    forget_camera: Callable[[str], None],
    move_camera: Callable[[str, str], None],
) -> APIRouter:
    router = APIRouter()
    lock = threading.Lock()  # one change at a time to the camera list

    def make_camera(name: str, form: CameraChange, old_source: str | None = None) -> dict:
        """The camera to save, or a 422 error with a message for the page."""
        try:
            if form.source.strip():
                source = clean_source(form.type, form.source)
            elif old_source is None:
                raise ValueError("Type a video file path or an RTSP address.")
            elif source_type(old_source) != form.type:
                raise ValueError("Type the new video file path or RTSP address.")
            else:
                source = old_source
            area = form.area.strip()
            camera = {"name": name, "area": area, "source": source, "checks": form.checks}
            check_camera(camera)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

        if "ppe" in camera["checks"] and camera["area"] not in ppe_areas:
            raise HTTPException(
                422,
                f"Check 2 has no PPE list for area {camera['area']}. Use one of: "
                f"{', '.join(ppe_areas)}. Or add the area under [areas] in config/ppe_check.toml.",
            )
        return camera

    def read_saved() -> list[dict]:
        """The saved cameras. A broken file is never saved over, so what is in it is not lost."""
        try:
            return load_cameras(camera_list.path)
        except ValueError as error:
            raise HTTPException(409, f"{error} Fix it by hand, then try again.") from None

    def find(cameras: list[dict], name: str) -> int:
        for index, camera in enumerate(cameras):
            if camera["name"] == name:
                return index
        raise HTTPException(404, f"There is no camera called {name}.")

    @router.get("/api/camera-list")
    def list_cameras() -> dict:
        cameras = [camera_for_page(camera) for camera in camera_list.all()]
        return {"data": {"cameras": cameras, "ppe_areas": ppe_areas}}

    @router.post("/api/camera-list", status_code=201)
    def add_camera(form: NewCamera) -> dict:
        camera = make_camera(form.name, form)
        with lock:
            cameras = read_saved()
            if any(each["name"] == camera["name"] for each in cameras):
                raise HTTPException(409, f"There is already a camera called {camera['name']}.")
            save_cameras(camera_list.path, cameras + [camera])
        return {"data": camera_for_page(camera)}

    @router.put("/api/camera-list/{name}")
    def change_camera(name: str, form: CameraChange) -> dict:
        with lock:
            cameras = read_saved()
            index = find(cameras, name)
            camera = make_camera(name, form, cameras[index]["source"])
            cameras[index] = camera
            save_cameras(camera_list.path, cameras)
        return {"data": camera_for_page(camera)}

    @router.put("/api/camera-list/{name}/name")
    def rename_camera(name: str, form: NewName) -> dict:
        """Give a camera a new name. Its zones, maps, photo and past alerts go with it."""
        with lock:
            cameras = read_saved()
            index = find(cameras, name)
            camera = {**cameras[index], "name": form.name.strip()}
            try:
                check_camera(camera)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            if any(each["name"] == camera["name"] for each in cameras):
                raise HTTPException(409, f"There is already a camera called {camera['name']}.")
            cameras[index] = camera
            save_cameras(camera_list.path, cameras)
            move_camera(name, camera["name"])
        return {"data": camera_for_page(camera)}

    @router.delete("/api/camera-list/{name}", status_code=204)
    def remove_camera(name: str) -> Response:
        with lock:
            cameras = read_saved()
            cameras.pop(find(cameras, name))
            save_cameras(camera_list.path, cameras)
            forget_camera(name)
        return Response(status_code=204)

    @router.post("/api/camera-test")
    def try_camera(form: SourceForm) -> Response:
        """A picture from a camera or video before it is saved, to see that it works."""
        try:
            source = clean_source(form.type, form.source)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        frame = grab_frame(source)
        if frame is None:
            raise HTTPException(503, NO_PICTURE[form.type])
        _, jpeg = cv2.imencode(".jpg", frame)
        # no-store: always show the camera as it is now, never an old picture.
        headers = {"Cache-Control": "no-store"}
        return Response(jpeg.tobytes(), media_type="image/jpeg", headers=headers)

    return router
