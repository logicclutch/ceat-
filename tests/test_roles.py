import pytest

from safety.roles import may, role_needed


@pytest.mark.parametrize(
    "method, path, needed",
    [
        ("GET", "/api/events", "viewer"),
        ("GET", "/api/report.pdf", "viewer"),
        ("POST", "/api/logout", "viewer"),
        ("POST", "/api/events/7/review", "supervisor"),
        ("PUT", "/api/cameras/mixer_1/zones", "supervisor"),
        ("PUT", "/api/cameras/mixer_1/floor-map", "supervisor"),
        ("PUT", "/api/camera-list/mixer_1", "admin"),
        ("POST", "/api/some-new-route", "admin"),
        ("GET", "/api/users", "admin"),
        ("DELETE", "/api/users/a@b.c", "admin"),
    ],
)
def test_role_needed(method, path, needed):
    assert role_needed(method, path) == needed


def test_each_role_can_do_what_the_one_before_it_can():
    assert may("admin", "supervisor") and may("supervisor", "viewer")
    assert not may("viewer", "supervisor") and not may("supervisor", "admin")


def test_an_unknown_role_may_do_nothing():
    assert not may("owner", "viewer")
