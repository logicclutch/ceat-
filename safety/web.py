"""Web page for the safety team: see alerts and trends, and set up the checks.

Run it from the Ceat folder:
    python3 -m safety.web config/web.toml
Then open http://127.0.0.1:8000 in a browser.

Everything needs a sign-in. The first person to open the page makes it,
with a name, an email and a password.
"""

import argparse
import logging
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated

import cv2
import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from safety.auth import SIGNED_IN_HOURS, Logins
from safety.camera import grab_frame
from safety.camera_files import load_lists, save_lists
from safety.camera_list import CameraList
from safety.check_models import BOX_CHECKS
from safety.clear_photos import clear_photo_path, save_clear_photo, taken_at
from safety.event_counts import (
    KINDS, camera_cards, count_by_area, count_by_hour, count_by_kind, count_by_shift,
    event_for_page,
)
from safety.event_store import EventStore
from safety.exit_page import ExitLooks
from safety.floor_map import make_floor_map, worst_error
from safety.camera_grid import GridViews
from safety.live_view import LiveViews
from safety.report import count_by_day
from safety.replay_keeper import ReplayKeeper
from safety.roles import may, refusal, role_needed
from safety.web_cameras import camera_routes
from safety.web_replays import replay_routes
from safety.web_report import report_routes
from safety.web_settings import load_web_settings
from safety.web_grid import grid_routes
from safety.web_sim3d import sim3d_routes
from safety.web_trends import trend_routes
from safety.web_users import user_routes

STATIC_FOLDER = Path(__file__).parent / "static"
# The 3D tracking demo: videos and tracks.json from videos/tools/sim3d/render.py.
SIM3D_FOLDER = Path(__file__).parent.parent / "videos" / "demo" / "sim3d"
MAX_FLOOR_POINTS = 50
# The dashboard's "last 7 days" chart. Today is the last of them.
DASHBOARD_DAYS = 7

COOKIE = "session"
# The sign-in page and what it needs to draw itself. Everything else needs a sign-in.
OPEN_TO_ALL = {
    "/login.html",
    "/js/login.js",
    "/style.css",
    "/logo.png",
    "/tyre.svg",
    "/fonts/ibm-plex-sans-400.woff2",
    "/fonts/ibm-plex-sans-600.woff2",
    "/fonts/space-grotesk.woff2",
    "/api/session",
    "/api/login",
    "/api/first-user",
}

# A spot on the picture: parts of its width and height, from 0 to 1.
Part = Annotated[float, Field(ge=0, le=1)]
# A spot on the floor: metres from the starting corner.
Metres = Annotated[float, Field(ge=-1000, le=1000)]


class PageFiles(StaticFiles):
    """The page's own files. The browser asks the server each time before using
    a saved copy, so after an update nobody is left with old scripts. Files
    that have not changed still load fast: the server just answers "not modified"."""

    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


class Zone(BaseModel):
    # Letters, numbers, spaces and . ( ) - _ only, so a name is always safe to show and save.
    name: str = Field(min_length=1, max_length=40, pattern=r"^\w[\w .()-]*$")
    points: list[tuple[Part, Part]] = Field(min_length=3, max_length=50)


class FloorPoint(BaseModel):
    picture: tuple[Part, Part]
    floor: tuple[Metres, Metres]


class SignIn(BaseModel):
    email: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class FirstUser(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    email: str = Field(max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


def create_app(settings: dict) -> FastAPI:
    # Read again on every use, so a change on the Cameras page shows at once.
    camera_list = CameraList(settings["cameras"]["path"])
    zones_path = Path(settings["zones"]["path"])
    floor_maps_path = Path(settings["floor_maps"]["path"])
    exit_zones_path = Path(settings["exit_zones"]["path"])
    clear_photo_folder = Path(settings["clear_photos"]["folder"])
    store = EventStore(settings["events"]["folder"])
    photo_folder = Path(settings["events"]["folder"]) / "photos"
    photo_folder.mkdir(parents=True, exist_ok=True)
    files_lock = threading.Lock()  # one save at a time to the zones, maps and photos
    logins = Logins(Path(settings["login"]["users"]))

    app = FastAPI(title="CEAT Safety Watch")

    @app.middleware("http")
    async def only_signed_in(request: Request, call_next):
        path = request.url.path
        if path in OPEN_TO_ALL:
            return await call_next(request)
        person = logins.who(request.cookies.get(COOKIE))
        if person is None:
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Please sign in."}, status_code=401)
            return RedirectResponse("/login.html", status_code=303)
        needed = role_needed(request.method, path)
        if not may(person["role"], needed):
            return JSONResponse({"detail": refusal(person["role"], needed)}, status_code=403)
        return await call_next(request)

    def signed_in(request: Request) -> dict:
        """Who sent this request. The check above has made sure someone is signed in."""
        return logins.who(request.cookies.get(COOKIE))

    def signed_in_name(request: Request) -> str:
        return signed_in(request)["name"]

    def remember(response: Response, email: str, name: str) -> None:
        """Give the browser a cookie that pages can't read and other sites can't send."""
        response.set_cookie(
            COOKIE,
            logins.sign_in(email, name),
            max_age=SIGNED_IN_HOURS * 3600,
            httponly=True,
            samesite="strict",
        )

    @app.get("/api/session")
    def session(request: Request) -> dict:
        """Who is signed in, and whether nobody has made a sign-in yet."""
        return {
            "data": {
                "user": logins.who(request.cookies.get(COOKIE)),
                "first_time": logins.nobody_yet(),
            }
        }

    @app.post("/api/login")
    def login(details: SignIn, response: Response) -> dict:
        if logins.must_wait():
            raise HTTPException(429, "Too many wrong tries. Wait a minute, then try again.")
        name = logins.check(details.email, details.password)
        if name is None:
            raise HTTPException(401, "That email and password do not match.")
        remember(response, details.email, name)
        return {"data": {"name": name}}

    @app.post("/api/first-user", status_code=201)
    def first_user(details: FirstUser, response: Response) -> dict:
        """Works once only, while nobody can sign in yet."""
        if not logins.add_first_user(details.name, details.email, details.password):
            raise HTTPException(409, "A sign-in already exists. Use it to sign in.")
        remember(response, details.email, details.name)
        return {"data": {"name": details.name}}

    @app.post("/api/logout", status_code=204)
    def logout(request: Request) -> Response:
        logins.sign_out(request.cookies.get(COOKIE))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE)
        return response

    def find_camera(name: str, check: str | None = None) -> dict:
        """The camera called `name`. With a check, it must be one that check watches."""
        camera = camera_list.by_name().get(name)
        if camera is None:
            raise HTTPException(404, f"There is no camera called {name}.")
        if check is not None and check not in camera["checks"]:
            raise HTTPException(404, f"Camera {name} is not watched by the {check} check.")
        return camera

    def check_area(area: str | None) -> None:
        """No area means the whole plant. Any other area must be in the settings."""
        if area is not None and area not in camera_list.areas():
            raise HTTPException(404, f"There is no area called {area}.")

    def save_zones(path: Path, camera: str, zones: list[Zone]) -> dict:
        names = [zone.name for zone in zones]
        if len(set(names)) != len(names):
            raise HTTPException(422, "Two zones have the same name. Give each zone its own name.")

        new_zones = [zone.model_dump() for zone in zones]
        with files_lock:
            all_zones = load_lists(path)
            all_zones[camera] = new_zones
            save_lists(path, all_zones)
        return {"data": new_zones}

    def clear_photo_time(camera: str) -> str | None:
        taken = taken_at(clear_photo_path(clear_photo_folder, camera))
        return taken.isoformat(timespec="seconds") if taken else None

    @app.get("/api/cameras")
    def list_cameras() -> dict:
        zones = load_lists(zones_path)
        floor_maps = load_lists(floor_maps_path)
        exit_zones = load_lists(exit_zones_path)
        # The source is left out on purpose: a camera address can hold a password.
        return {
            "data": [
                {
                    "name": name,
                    "area": camera["area"],
                    "checks": camera["checks"],
                    "zones": zones.get(name, []),
                    "floor_points": floor_maps.get(name, []),
                    "floor_error": floor_error(floor_maps.get(name, [])),
                    "exit_zones": exit_zones.get(name, []),
                    "clear_photo_time": clear_photo_time(name),
                }
                for name, camera in camera_list.by_name().items()
            ]
        }

    @app.get("/api/cameras/{name}/snapshot")
    def camera_snapshot(name: str) -> Response:
        frame = grab_frame(find_camera(name)["source"])
        if frame is None:
            raise HTTPException(503, "Could not get a picture from this camera.")
        _, jpeg = cv2.imencode(".jpg", frame)
        # no-store: always show the camera as it is now, never an old picture.
        headers = {"Cache-Control": "no-store"}
        return Response(jpeg.tobytes(), media_type="image/jpeg", headers=headers)

    @app.put("/api/cameras/{name}/zones")
    def update_zones(name: str, zones: list[Zone]) -> dict:
        find_camera(name, "ppe")
        return save_zones(zones_path, name, zones)

    @app.put("/api/cameras/{name}/exit-zones")
    def update_exit_zones(name: str, zones: list[Zone]) -> dict:
        find_camera(name, "exit")
        return save_zones(exit_zones_path, name, zones)

    @app.post("/api/cameras/{name}/clear-photo")
    def take_clear_photo(name: str) -> dict:
        """Save the camera's picture now as its clear photo. Check 4 compares with it."""
        frame = grab_frame(find_camera(name, "exit")["source"])
        if frame is None:
            raise HTTPException(503, "Could not get a picture from this camera.")
        with files_lock:
            save_clear_photo(clear_photo_path(clear_photo_folder, name), frame)
        return {"data": {"clear_photo_time": clear_photo_time(name)}}

    @app.get("/api/cameras/{name}/clear-photo")
    def show_clear_photo(name: str) -> Response:
        find_camera(name, "exit")
        path = clear_photo_path(clear_photo_folder, name)
        if not path.exists():
            raise HTTPException(404, f"Camera {name} has no clear photo yet.")
        # no-store: after a new photo is taken, never show the old one.
        headers = {"Cache-Control": "no-store"}
        return Response(path.read_bytes(), media_type="image/jpeg", headers=headers)

    @app.put("/api/cameras/{name}/floor-map")
    def update_floor_map(name: str, points: list[FloorPoint]) -> dict:
        """Save a camera's floor points. An empty list removes its floor map."""
        find_camera(name, "forklift")
        if len(points) > MAX_FLOOR_POINTS:
            raise HTTPException(422, f"Use at most {MAX_FLOOR_POINTS} floor points.")

        new_points = [point.model_dump(mode="json") for point in points]
        error = None
        if new_points:
            try:
                error = round(worst_error(make_floor_map(new_points), new_points), 2)
            except ValueError as problem:
                raise HTTPException(422, str(problem)) from problem

        with files_lock:
            all_maps = load_lists(floor_maps_path)
            all_maps[name] = new_points
            save_lists(floor_maps_path, all_maps)
        return {"data": {"floor_points": new_points, "floor_error": error}}

    @app.get("/api/events")
    def list_events(
        limit: int = Query(50, ge=1, le=500),
        area: str | None = None,
        kind: Annotated[list[str] | None, Query()] = None,
    ) -> dict:
        """The newest events first. `kind` can be given more than once, e.g. kind=ppe&kind=zone."""
        check_area(area)
        for each in kind or []:
            if each not in KINDS:
                raise HTTPException(422, f"Unknown kind {each}. Use one of {', '.join(KINDS)}.")
        return {"data": [event_for_page(row) for row in store.newest(limit, area, kind)]}

    @app.get("/api/summary")
    def summary(area: str | None = None) -> dict:
        check_area(area)
        today = date.today()
        first_day = today - timedelta(days=DASHBOARD_DAYS - 1)
        start = datetime.combine(first_day, datetime.min.time())
        events = store.between(start, start + timedelta(days=DASHBOARD_DAYS))
        chosen = [event for event in events if area is None or event["area"] == area]
        chosen_cameras = [c for c in camera_list.all() if area is None or c["area"] == area]
        return {
            "data": {
                "today": count_by_kind(chosen, today),
                "yesterday": count_by_kind(chosen, today - timedelta(days=1)),
                "today_by_hour": count_by_hour(chosen, today),
                "today_by_shift": count_by_shift(chosen, today, settings["shifts"]),
                "shifts": [
                    {"name": shift.name, "start": shift.start.strftime("%H:%M")}
                    for shift in settings["shifts"]
                ],
                # Always the whole plant, for the area buttons.
                "areas": count_by_area(events, camera_list.all(), today),
                "cameras": camera_cards(chosen, chosen_cameras, today),
                "last_7_days": count_by_day(chosen, first_day, DASHBOARD_DAYS),
            }
        }

    def forget_camera(name: str) -> None:
        """Remove a camera's zones, floor map, exit zones and clear photo.

        So a new camera that gets the same name starts clean.
        """
        with files_lock:
            for path in (zones_path, floor_maps_path, exit_zones_path):
                lists = load_lists(path)
                if name in lists:
                    del lists[name]
                    save_lists(path, lists)
            clear_photo_path(clear_photo_folder, name).unlink(missing_ok=True)

    def move_camera(old: str, new: str) -> None:
        """Move a renamed camera's zones, floor map, exit zones, clear photo and events."""
        with files_lock:
            for path in (zones_path, floor_maps_path, exit_zones_path):
                lists = load_lists(path)
                if old in lists:
                    lists[new] = lists.pop(old)
                    save_lists(path, lists)
            photo = clear_photo_path(clear_photo_folder, old)
            if photo.exists():
                photo.replace(clear_photo_path(clear_photo_folder, new))
        store.rename_camera(old, new)

    # The models whose boxes the check pages draw: fire for Check 1, PPE for Check 2.
    box_models = {check: settings[check]["model"] for check in BOX_CHECKS}
    # main() starts it. Tests call app.state.replays.update() themselves.
    app.state.replays = ReplayKeeper(
        Path(settings["replays"]["folder"]),
        camera_list,
        box_models,
        settings["fire"]["rules"],
    )

    app.include_router(trend_routes(store, camera_list, settings["shifts"], signed_in_name))
    app.include_router(report_routes(store, camera_list, settings["shifts"]))
    app.include_router(user_routes(logins, signed_in))
    app.include_router(
        camera_routes(camera_list, settings["ppe_areas"], forget_camera, move_camera)
    )
    app.state.live = LiveViews(box_models, settings["fire"]["rules"])
    app.include_router(
        replay_routes(app.state.replays, app.state.live, find_camera, settings["ppe"],
                      ExitLooks(settings), Path(settings["zones"]["path"]))
    )

    app.state.grid = GridViews()
    app.include_router(grid_routes(camera_list, app.state.grid, find_camera))
    app.include_router(sim3d_routes(Path(settings.get("sim3d_folder", SIM3D_FOLDER))))

    # Mounted last, so the /api addresses above are matched first.
    app.mount("/photos", StaticFiles(directory=photo_folder), name="photos")
    app.mount("/", PageFiles(directory=STATIC_FOLDER, html=True), name="page")
    return app


def floor_error(points: list[dict]) -> float | None:
    """How well a camera's floor points fit, in metres. None if they do not make a map."""
    try:
        return round(worst_error(make_floor_map(points), points), 2)
    except ValueError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Web page to see alerts, and set up the checks' zones, maps and photos."
    )
    parser.add_argument("settings", help="web settings file, e.g. config/web.toml")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="use 0.0.0.0 to let other computers on the plant network open the page",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app = create_app(load_web_settings(args.settings))
    app.state.replays.start()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
