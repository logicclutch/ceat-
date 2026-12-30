"""What goes in an audit report, as plain lines and tables.

The Excel and the PDF report are both made from these, so they hold the same
numbers. A report is a dict with:
    area      the area, or None for the whole plant
    made_at   when it was made
    made_by   who made it
    days      how many days it covers
    trends    the numbers from trends.make_trends
    reviews   how many events are new, confirmed and false alarms
    events    the events counted, each with its "shift" added
"""

KIND_NAMES = {
    "fire": "Fire & smoke",
    "ppe": "PPE missing",
    "zone": "In restricted area",
    "forklift": "Forklift near-miss",
    "exit": "Blocked exit",
}

Table = tuple[str, list[str], list[list]]


def summary_lines(report: dict) -> list[str]:
    trends = report["trends"]
    reviews = report["reviews"]
    week = trends["week_on_week"]
    week_line = f"Last 7 days: {week['this_week']}. The 7 days before: {week['last_week']}."
    if week["change_percent"] is not None:
        week_line += f" Change: {week['change_percent']:+d}%."
    return [
        "CEAT Safety Watch: audit report",
        f"Period: {trends['first_day']} to {trends['last_day']} ({report['days']} days)",
        f"Area: {report['area'] or 'whole plant'}",
        f"Made: {report['made_at']:%Y-%m-%d %H:%M} by {report['made_by']}",
        f"Confirmed events: {trends['total']}",
        f"Not counted, marked as false alarms: {reviews['false_alarm']}",
        f"Not counted, not reviewed yet: {reviews['new']}",
        week_line,
    ]


def report_tables(report: dict) -> list[Table]:
    """Each table as (title, column names, rows)."""
    trends = report["trends"]
    pareto_header = ["Events", "Share %", "Running share %"]
    return [
        (
            "By check",
            ["Check", "Events"],
            [[KIND_NAMES[kind], count] for kind, count in trends["by_kind"].items()],
        ),
        ("By area", ["Area", *pareto_header], pareto_rows(trends["by_area"])),
        ("By type", ["Type", *pareto_header], pareto_rows(trends["by_type"])),
        (
            "By shift",
            ["Shift", "Starts", "Hours", "Events", "Per shift", "Per hour"],
            [
                [row["name"], row["start"], row["hours"], row["count"], row["per_shift"],
                 row["per_hour"]]
                for row in trends["by_shift"]
            ],
        ),
        (
            "By week",
            ["Week starting", "Events"],
            [[row["week"], row["count"]] for row in trends["by_week"]],
        ),
        (
            "By day",
            ["Day", "Events", "7-day average"],
            [[row["day"], row["count"], row["average"]] for row in trends["daily"]],
        ),
        (
            "Events",
            ["ID", "Started", "Shift", "Camera", "Area", "Alert", "Score", "Alerts",
             "Confirmed by"],
            [event_row(event) for event in report["events"]],
        ),
    ]


def pareto_rows(rows: list[dict]) -> list[list]:
    return [[row["name"], row["count"], row["share"], row["running_share"]] for row in rows]


def event_row(event: dict) -> list:
    started = event["time"][:16].replace("T", " ")  # to the minute: "2026-12-16 09:30"
    return [
        event["id"], started, event["shift"], event["camera"], event["area"], event["label"],
        event["score"], event["alerts"], event["reviewed_by"],
    ]
