import pytest

from tests.helpers import USER

VIEWER = {"name": "Ravi", "email": "ravi@ceat.test", "password": "viewer-pass", "role": "viewer"}
SUPERVISOR = {"name": "Meena", "email": "meena@ceat.test", "password": "super-pass", "role": "supervisor"}


def add(client, person):
    response = client.post("/api/users", json=person)
    assert response.status_code == 201, response.text


def sign_in_as(client, person):
    client.post("/api/logout")
    login = {"email": person["email"], "password": person["password"]}
    assert client.post("/api/login", json=login).status_code == 200


@pytest.fixture
def team(client):
    add(client, VIEWER)
    add(client, SUPERVISOR)
    return client


def test_the_first_person_is_an_admin(client):
    assert client.get("/api/session").json()["data"]["user"]["role"] == "admin"


def test_an_admin_adds_people_with_roles(team):
    people = {person["email"]: person["role"] for person in team.get("/api/users").json()["data"]}

    assert people == {USER["email"]: "admin", VIEWER["email"]: "viewer", SUPERVISOR["email"]: "supervisor"}


def test_the_user_list_never_shows_passwords(team):
    for person in team.get("/api/users").json()["data"]:
        assert set(person) == {"email", "name", "role"}


def test_the_same_email_cannot_be_added_twice(team):
    assert team.post("/api/users", json=VIEWER).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [{"role": "owner"}, {"email": "nope"}, {"password": "short"}],
    ids=["bad-role", "bad-email", "short-password"],
)
def test_bad_new_people_are_refused(client, changes):
    assert client.post("/api/users", json=VIEWER | changes).status_code == 422


def test_a_viewer_reads_but_cannot_change(team):
    sign_in_as(team, VIEWER)

    assert team.get("/api/events").status_code == 200
    assert team.get("/api/report?days=7").status_code == 200
    assert team.post("/api/events/1/review", json={"review": "confirmed"}).status_code == 403
    assert team.put("/api/cameras/mixer_1/zones", json=[]).status_code == 403
    assert team.get("/api/users").status_code == 403


def test_a_supervisor_draws_zones_but_cannot_manage_people(team):
    sign_in_as(team, SUPERVISOR)

    assert team.put("/api/cameras/mixer_1/zones", json=[]).status_code == 200
    assert team.get("/api/users").status_code == 403
    assert team.post("/api/users", json=VIEWER | {"email": "x@ceat.test"}).status_code == 403


def test_the_refusal_says_what_is_needed(team):
    sign_in_as(team, VIEWER)

    detail = team.get("/api/users").json()["detail"]

    assert "admin" in detail and "viewer" in detail


def test_an_admin_changes_a_role_and_it_works_at_once(team):
    assert team.put(f"/api/users/{VIEWER['email']}/role", json={"role": "supervisor"}).status_code == 200
    sign_in_as(team, VIEWER)

    assert team.put("/api/cameras/mixer_1/zones", json=[]).status_code == 200


def test_a_removed_person_is_signed_out(team):
    sign_in_as(team, VIEWER)
    viewer_cookie = team.cookies.get("session")
    sign_in_as(team, USER)

    assert team.delete(f"/api/users/{VIEWER['email']}").status_code == 204

    team.cookies.set("session", viewer_cookie)
    assert team.get("/api/events").status_code == 401


def test_an_admin_cannot_change_or_remove_themselves(team):
    assert team.put(f"/api/users/{USER['email']}/role", json={"role": "viewer"}).status_code == 409
    assert team.delete(f"/api/users/{USER['email']}").status_code == 409


def test_unknown_people_are_not_found(team):
    assert team.put("/api/users/ghost@ceat.test/role", json={"role": "viewer"}).status_code == 404
    assert team.delete("/api/users/ghost@ceat.test").status_code == 404
