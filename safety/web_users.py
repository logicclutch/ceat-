"""Web routes for the Users page: who may sign in, and with which role.

Only admins reach these (see roles.py). An admin cannot change their own role or
remove themselves, so the page always keeps at least one admin.
"""

from typing import Annotated, Callable, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from safety.auth import Logins

Role = Literal["viewer", "supervisor", "admin"]


class NewUser(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    email: str = Field(max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)
    role: Role


class NewRole(BaseModel):
    role: Role


def user_routes(logins: Logins, signed_in: Callable[[Request], dict]) -> APIRouter:
    router = APIRouter()

    def not_yourself(request: Request, email: str) -> None:
        if email == signed_in(request)["email"]:
            raise HTTPException(409, "You cannot change your own sign-in. Ask another admin.")

    @router.get("/api/users")
    def list_users() -> dict:
        return {"data": logins.list_users()}

    @router.post("/api/users", status_code=201)
    def add_user(details: NewUser) -> dict:
        if not logins.add_user(details.name, details.email, details.password, details.role):
            raise HTTPException(409, f"{details.email} can already sign in.")
        return {"data": logins.list_users()}

    @router.put("/api/users/{email}/role")
    def set_role(email: str, details: NewRole, request: Request) -> dict:
        not_yourself(request, email)
        if not logins.set_role(email, details.role):
            raise HTTPException(404, f"Nobody signs in as {email}.")
        return {"data": logins.list_users()}

    @router.delete("/api/users/{email}", status_code=204)
    def remove_user(email: str, request: Request) -> Response:
        not_yourself(request, email)
        if not logins.remove_user(email):
            raise HTTPException(404, f"Nobody signs in as {email}.")
        return Response(status_code=204)

    return router
