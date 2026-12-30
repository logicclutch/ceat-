"""Check 5 on the web page: review events, see trends and heatmaps, download audit reports.

Trends count every event except false alarms, or only confirmed ones if asked.
Audit reports always count only confirmed events.
"""

from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

import cv2
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel

from safety.camera import grab_frame
from safety.camera_list import CameraList
from safety.event_counts import event_for_page
from safety.event_store import EventStore
from safety.heatmap import draw_heatmap
from safety.periods import chosen_period
from safety.report_excel import excel_report
from safety.report_pdf import pdf_report
from safety.shifts import Shift, shift_of
from safety.trends import AVERAGE_DAYS, LOOK_BACK_DAYS, counted, day_of, make_trends, review_counts

Days = Annotated[int, Query(ge=7, le=366)]
EXCEL_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Review(BaseModel):
    review: Literal["new", "confirmed", "false_alarm"]


def trend_routes(
    store: EventStore,
    camera_list: CameraList,
    shifts: list[Shift],
    signed_in_name: Callable[[Request], str],
) -> APIRouter:
    router = APIRouter()

    def recent_events(days: int, area: str | None) -> tuple[date, list[dict]]:
        """The first day of the last `days` days, and the events from 7 days before it."""
        return period_events(date.today() - timedelta(days=days - 1), days, area)

    def period_events(first_day: date, days: int, area: str | None) -> tuple[date, list[dict]]:
        """The first day, and the events of the `days` days from it and the 7 days before it."""
        if area is not None and area not in camera_list.areas():
            raise HTTPException(404, f"There is no area called {area}.")
        events = store.between(
            midnight(first_day - timedelta(days=LOOK_BACK_DAYS)),
            midnight(first_day + timedelta(days=days)),
        )
        if area is not None:
            events = [event for event in events if event["area"] == area]
        return first_day, events

    @router.post("/api/events/{event_id}/review")
    def review_event(event_id: int, details: Review, request: Request) -> dict:
        who = signed_in_name(request)
        event = store.set_review(event_id, details.review, who, datetime.now())
        if event is None:
            raise HTTPException(404, f"There is no event {event_id}.")
        return {"data": event_for_page(event)}

    @router.get("/api/trends")
    def trends(days: Days = 28, area: str | None = None, confirmed_only: bool = False) -> dict:
        first_day, events = recent_events(days, area)
        in_period = from_day(events, first_day)
        per_camera = Counter(event["camera"] for event in counted(in_period, confirmed_only))
        return {
            "data": {
                "trends": make_trends(counted(events, confirmed_only), first_day, days, shifts),
                "reviews": review_counts(in_period),
                "cameras": [
                    {"name": name, "area": camera["area"], "count": per_camera[name]}
                    for name, camera in camera_list.by_name().items()
                    if area is None or camera["area"] == area
                ],
            }
        }

    @router.get("/api/cameras/{name}/heatmap")
    def heatmap(name: str, days: Days = 28, confirmed_only: bool = False) -> Response:
        """The camera's picture now, with where its events happened drawn on it."""
        camera = camera_list.by_name().get(name)
        if camera is None:
            raise HTTPException(404, f"There is no camera called {name}.")
        first_day, events = recent_events(days, None)
        spots = [
            (event["spot_x"], event["spot_y"])
            for event in counted(from_day(events, first_day), confirmed_only)
            if event["camera"] == name and event["spot_x"] is not None
        ]
        frame = grab_frame(camera["source"])
        if frame is None:
            raise HTTPException(503, "Could not get a picture from this camera.")
        _, jpeg = cv2.imencode(".jpg", draw_heatmap(frame, spots))
        return Response(jpeg.tobytes(), media_type="image/jpeg", headers=NO_STORE)

    def audit_report(
        request: Request, days: int, start: date | None, end: date | None, area: str | None
    ) -> dict:
        """Everything an audit report holds. Only confirmed events are counted."""
        try:
            first_day, days = chosen_period(days, start, end, date.today())
        except ValueError as problem:
            raise HTTPException(422, str(problem)) from None
        if days < AVERAGE_DAYS:
            raise HTTPException(422, f"An audit report needs at least {AVERAGE_DAYS} days.")
        first_day, events = period_events(first_day, days, area)
        confirmed = counted(events, confirmed_only=True)
        return {
            "area": area,
            "made_at": datetime.now(),
            "made_by": signed_in_name(request),
            "days": days,
            "trends": make_trends(confirmed, first_day, days, shifts),
            "reviews": review_counts(from_day(events, first_day)),
            "events": [
                event | {"shift": shift_of(datetime.fromisoformat(event["time"]), shifts)[0]}
                for event in from_day(confirmed, first_day)
            ],
        }

    @router.get("/api/report.xlsx")
    def excel(
        request: Request,
        days: Days = 28,
        start: date | None = None,
        end: date | None = None,
        area: str | None = None,
    ) -> Response:
        report = audit_report(request, days, start, end, area)
        return download(excel_report(report), EXCEL_TYPE, file_name(report, "xlsx"))

    @router.get("/api/report.pdf")
    def pdf(
        request: Request,
        days: Days = 28,
        start: date | None = None,
        end: date | None = None,
        area: str | None = None,
    ) -> Response:
        report = audit_report(request, days, start, end, area)
        return download(pdf_report(report), "application/pdf", file_name(report, "pdf"))

    return router


NO_STORE = {"Cache-Control": "no-store"}


def midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())


def from_day(events: list[dict], first_day: date) -> list[dict]:
    return [event for event in events if day_of(event) >= first_day]


def file_name(report: dict, extension: str) -> str:
    trends = report["trends"]
    return f"ceat-safety-report-{trends['first_day']}-to-{trends['last_day']}.{extension}"


def download(content: bytes, media_type: str, name: str) -> Response:
    """A file the browser saves instead of showing."""
    headers = NO_STORE | {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(content, media_type=media_type, headers=headers)
