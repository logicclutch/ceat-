"""Who may do what on the web page.

There are three roles. Each one can do everything the one before it can:

    viewer      looks at every page and downloads reports
    supervisor  also reviews alerts and draws zones, floor maps and clear photos
    admin       also changes the camera list and the people who may sign in

Reading (GET) is open to every role. Any change is for admins only, unless it
is in the short list below. So a new change route stays locked until someone
decides who may use it.
"""

import re

ROLES = ("viewer", "supervisor", "admin")
FIRST_ROLE = "admin"  # the person who sets up the page runs it
OLD_USER_ROLE = "admin"  # people saved before roles existed set the page up, so they keep full power

READ_METHODS = {"GET", "HEAD"}
ANYONE_MAY_CHANGE = {"/api/logout"}
SUPERVISOR_MAY_CHANGE = [
    re.compile(r"/api/events/[^/]+/review"),
    re.compile(r"/api/cameras/[^/]+/(zones|exit-zones|floor-map|clear-photo)"),
]
ADMIN_ONLY_TO_READ = re.compile(r"/api/users(/.*)?")


def role_needed(method: str, path: str) -> str:
    """The lowest role that may send this request."""
    if ADMIN_ONLY_TO_READ.fullmatch(path):
        return "admin"
    if method in READ_METHODS or path in ANYONE_MAY_CHANGE:
        return "viewer"
    if any(rule.fullmatch(path) for rule in SUPERVISOR_MAY_CHANGE):
        return "supervisor"
    return "admin"


def may(role: str, needed: str) -> bool:
    """True if `role` is `needed` or above it. An unknown role may do nothing."""
    if role not in ROLES:
        return False
    return ROLES.index(role) >= ROLES.index(needed)


def refusal(role: str, needed: str) -> str:
    """What to tell someone whose role is too low."""
    who = "an admin" if needed == "admin" else f"a {needed} or an admin"
    return f"Only {who} can do this. Your role is {role}."
