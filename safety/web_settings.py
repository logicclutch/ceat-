"""Read the web page's settings, and the settings file of each check it shows.

config/web.toml names each check's own settings file. From those, the page
takes the camera list, the events folder, Check 1's model and rules (for the
replays), Check 2's zones file and areas, Check 3's floor maps file, and
Check 4's exit zones file and clear photos folder. config/web.toml also has
the shift timetable, for Check 5.
"""

import tomllib

from safety import exit_check, forklift_check, ppe_check
from safety.shifts import make_shifts

CHECKS = ("fire", "ppe", "forklift", "exit")


def read_toml(path: str) -> dict:
    with open(path, "rb") as file:
        return tomllib.load(file)


def load_web_settings(path: str) -> dict:
    """Return everything the web page needs, or raise ValueError with a clear message."""
    web = read_toml(path)
    missing = [check for check in CHECKS if check not in web["checks"]]
    if missing:
        raise ValueError(f"[checks] in {path} needs a settings file for: {', '.join(missing)}.")

    checks = {check: read_toml(web["checks"][check]) for check in CHECKS}
    for part in ("model", "rules"):
        if part not in checks["fire"]:
            raise ValueError(f"The fire check's settings need a [{part}] part, for the replays.")
    ppe_check.check_settings(checks["ppe"])
    forklift_check.check_settings(checks["forklift"])
    exit_check.check_settings(checks["exit"])

    folders = {settings["events"]["folder"] for settings in checks.values()}
    if len(folders) != 1:
        raise ValueError(
            "Every check must save alerts to the same events folder, so the page sees them all."
        )
    camera_lists = {settings["cameras"]["path"] for settings in checks.values()}
    if len(camera_lists) != 1:
        raise ValueError(
            "Every check must read the same camera list, so the Cameras page changes them all."
        )

    events_folder = folders.pop()
    return {
        "login": web["login"],
        "shifts": make_shifts(web.get("shifts", [])),
        "events": {"folder": events_folder},
        # The check pages replay each video file, with the fire, PPE and forklift boxes.
        "fire": {"model": checks["fire"]["model"], "rules": checks["fire"]["rules"]},
        "ppe": {
            "model": checks["ppe"]["model"],
            # What each area needs, so the PPE page can say who is missing what.
            "areas": checks["ppe"]["areas"],
            "rules": checks["ppe"]["rules"],
        },
        "forklift": {"model": checks["forklift"]["model"]},
        # The exit page finds people with this model, and judges zones with these rules.
        "exit": {"model": checks["exit"]["people_model"], "rules": checks["exit"]["rules"]},
        "replays": {"folder": f"{events_folder}/replays"},
        "cameras": {"path": camera_lists.pop()},
        # A camera with Check 2 ticked must be in one of these areas.
        "ppe_areas": list(checks["ppe"]["areas"]),
        "zones": checks["ppe"]["zones"],
        "floor_maps": checks["forklift"]["floor_maps"],
        "exit_zones": checks["exit"]["exit_zones"],
        "clear_photos": checks["exit"]["clear_photos"],
    }

