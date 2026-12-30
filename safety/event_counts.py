"""Sort events into the page's groups, and count them for the web page."""

from datetime import date, datetime
from pathlib import Path

from safety.blocked_rules import BLOCKED_PREFIX
from safety.camera_sources import source_type
from safety.near_miss import NEAR_MISS_PREFIX
from safety.ppe_rules import PPE_PREFIX, ZONE_PREFIX
from safety.shifts import Shift, shift_of

# The groups the page shows: Check 1 (fire), Check 2 (ppe, zone), Check 3 (forklift),
# Check 4 (exit).
KINDS = ("fire", "ppe", "zone", "forklift", "exit")
HOURS_IN_A_DAY = 24


def event_kind(label: str) -> str:
    """Sort an alert label into one of the page's groups."""
    if label in ("fire", "smoke"):
        return "fire"
    if label.startswith(ZONE_PREFIX):
        return "zone"
    if label.startswith(PPE_PREFIX):
        return "ppe"
    if label.startswith(NEAR_MISS_PREFIX):
        return "forklift"
    if label.startswith(BLOCKED_PREFIX):
        return "exit"
    return "other"


def event_for_page(row: dict) -> dict:
    """An event from the event store, as the page shows it."""
    photo_url = f"/photos/{Path(row['photo']).name}" if row["photo"] else None
    return {
        "id": row["id"],
        "time": row["time"],
        "camera": row["camera"],
        "area": row["area"],
        "label": row["label"],
        "score": row["score"],
        "kind": row["kind"],
        "alerts": row["alerts"],
        "review": row["review"],
        "reviewed_by": row["reviewed_by"],
        "photo_url": photo_url,
    }


def count_by_kind(events: list[dict], day: date) -> dict[str, int]:
    counts = {"all": 0} | {kind: 0 for kind in KINDS}
    for event in events:
        if datetime.fromisoformat(event["time"]).date() != day:
            continue
        counts["all"] += 1
        kind = event_kind(event["label"])
        if kind in counts:
            counts[kind] += 1
    return counts


def count_by_hour(events: list[dict], day: date) -> dict[str, list[int]]:
    """Events in each hour of the day, for each group. Used for the small bar charts."""
    counts = {kind: [0] * HOURS_IN_A_DAY for kind in KINDS}
    for event in events:
        time = datetime.fromisoformat(event["time"])
        kind = event_kind(event["label"])
        if time.date() == day and kind in counts:
            counts[kind][time.hour] += 1
    return counts


def count_by_shift(events: list[dict], day: date, shifts: list[Shift]) -> dict[str, list[int]]:
    """Events on one day in each shift, for each group. Shifts are in start-time order.

    An event at 03:00 belongs to the shift that started the evening before.
    """
    names = [shift.name for shift in shifts]
    counts = {kind: [0] * len(names) for kind in KINDS}
    for event in events:
        time = datetime.fromisoformat(event["time"])
        kind = event_kind(event["label"])
        if time.date() == day and kind in counts:
            name, _ = shift_of(time, shifts)
            counts[kind][names.index(name)] += 1
    return counts


def count_by_area(events: list[dict], cameras: list[dict], day: date) -> list[dict]:
    """Cameras and events in each plant area on one day. Used for the area buttons."""
    areas = {}
    for camera in cameras:
        areas.setdefault(camera["area"], {"name": camera["area"], "cameras": 0, "today": 0})
        areas[camera["area"]]["cameras"] += 1
    for event in events:
        if event["area"] in areas and datetime.fromisoformat(event["time"]).date() == day:
            areas[event["area"]]["today"] += 1
    return list(areas.values())


def count_by_label(events: list[dict], day: date) -> list[dict]:
    """Each alert label seen on one day: how often, and the time of the last one.

    The most frequent label comes first.
    """
    rows = {}
    for event in events:
        if datetime.fromisoformat(event["time"]).date() != day:
            continue
        label = event["label"]
        if label not in rows:
            rows[label] = {"label": label, "kind": event_kind(label), "count": 0, "latest": ""}
        rows[label]["count"] += 1
        rows[label]["latest"] = max(rows[label]["latest"], event["time"])
    return sorted(rows.values(), key=lambda row: row["count"], reverse=True)


def count_waiting(events: list[dict], day: date) -> int:
    """Alerts of one day that nobody has marked as confirmed or false alarm yet."""
    return sum(
        1
        for event in events
        if datetime.fromisoformat(event["time"]).date() == day and event["review"] == "new"
    )


def camera_cards(events: list[dict], cameras: list[dict], day: date) -> list[dict]:
    """One card per camera for the dashboard: what it is and its alerts on `day`.

    The camera's source is left out on purpose: it can hold a password.
    """
    cards = []
    for camera in cameras:
        mine = [event for event in events if event["camera"] == camera["name"]]
        cards.append(
            {
                "name": camera["name"],
                "area": camera["area"],
                "type": source_type(camera["source"]),
                "checks": camera["checks"],
                "today": count_by_kind(mine, day),
                "by_hour": count_by_hour(mine, day),
                "labels": count_by_label(mine, day),
                "waiting": count_waiting(mine, day),
            }
        )
    return cards
