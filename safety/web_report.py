"""Web routes for the Reports page: a report on real alerts, and the same alerts as a CSV.

A report covers the last `days` days, or the days from `start` to `end` (both included).
"""

from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response

from safety.camera_list import CameraList
from safety.event_store import EventStore
from safety.periods import chosen_period
from safety.report import chosen_events, make_report, report_csv
from safety.shifts import Shift

ReportDays = Annotated[int, Query(ge=1, le=366)]
Check = Literal["fire", "ppe", "zone", "forklift", "exit"]


def report_routes(store: EventStore, camera_list: CameraList, shifts: list[Shift]) -> APIRouter:
    router = APIRouter()

    def report_events(
        days: int, start: date | None, end: date | None, camera: str | None, check: str | None
    ) -> tuple[date, int, list[dict]]:
        """The first day, the number of days, and the chosen events of those days."""
        if camera is not None and camera not in camera_list.by_name():
            raise HTTPException(404, f"There is no camera called {camera}.")
        try:
            first_day, days = chosen_period(days, start, end, date.today())
        except ValueError as problem:
            raise HTTPException(422, str(problem)) from None
        events = store.between(midnight(first_day), midnight(first_day + timedelta(days=days)))
        return first_day, days, chosen_events(events, camera, check)

    @router.get("/api/report")
    def report(
        days: ReportDays = 7,
        start: date | None = None,
        end: date | None = None,
        camera: str | None = None,
        check: Check | None = None,
        confirmed_only: bool = False,
    ) -> dict:
        first_day, days, events = report_events(days, start, end, camera, check)
        return {"data": make_report(events, first_day, days, shifts, confirmed_only)}

    @router.get("/api/report.csv")
    def csv_file(
        days: ReportDays = 7,
        start: date | None = None,
        end: date | None = None,
        camera: str | None = None,
        check: Check | None = None,
    ):
        first_day, days, events = report_events(days, start, end, camera, check)
        last_day = first_day + timedelta(days=days - 1)
        name = f"ceat-report-{first_day.isoformat()}-to-{last_day.isoformat()}.csv"
        headers = {
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        }
        return Response(report_csv(events), media_type="text/csv", headers=headers)

    return router


def midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())
