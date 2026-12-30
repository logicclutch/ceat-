"""Who may sign in to the web page, and who is signed in right now.

The password itself is never saved. The users file keeps a scrambled copy that
cannot be turned back into the password. People stay signed in for 12 hours,
or until the web page server stops.

Each person has a role (see roles.py). The role is read from the users file on
every request, so a new role, or a removed person, counts straight away.
"""

import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path

from safety.roles import FIRST_ROLE, OLD_USER_ROLE, ROLES

SCRAMBLE_ROUNDS = 600_000  # slow on purpose, so guessing passwords takes a very long time
SIGNED_IN_HOURS = 12
WRONG_TRIES = 5  # after this many wrong passwords...
WAIT_SECONDS = 60  # ...nobody can try again for this long


def scramble(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), SCRAMBLE_ROUNDS
    ).hex()


class Logins:
    def __init__(self, users_path: Path):
        self.users_path = users_path
        self.signed_in: dict[str, dict] = {}  # cookie value -> {"email", "name", "ends"}
        self.wrong_tries: list[float] = []  # the time of each recent wrong password
        self.lock = threading.Lock()

    def load_users(self) -> dict:
        if not self.users_path.exists():
            return {}
        return json.loads(self.users_path.read_text())

    def nobody_yet(self) -> bool:
        return not self.load_users()

    def add_first_user(self, name: str, email: str, password: str) -> bool:
        """Make the first sign-in, an admin. False if one already exists."""
        with self.lock:  # two people opening the page at once must not both become the first
            users = self.load_users()
            if users:
                return False
            users[email.strip().lower()] = new_user(name, password, FIRST_ROLE)
            self._save(users)
            return True

    def list_users(self) -> list[dict]:
        """Everyone who may sign in, as {"email", "name", "role"}, by name."""
        people = [
            {"email": email, "name": user["name"], "role": role_of(user)}
            for email, user in self.load_users().items()
        ]
        return sorted(people, key=lambda person: (person["name"].lower(), person["email"]))

    def add_user(self, name: str, email: str, password: str, role: str) -> bool:
        """False if someone already signs in with this email."""
        if role not in ROLES:
            raise ValueError(f"There is no role called {role}.")
        email = email.strip().lower()
        with self.lock:
            users = self.load_users()
            if email in users:
                return False
            users[email] = new_user(name, password, role)
            self._save(users)
            return True

    def set_role(self, email: str, role: str) -> bool:
        """False if nobody signs in with this email."""
        if role not in ROLES:
            raise ValueError(f"There is no role called {role}.")
        with self.lock:
            users = self.load_users()
            if email not in users:
                return False
            users[email]["role"] = role
            self._save(users)
            return True

    def remove_user(self, email: str) -> bool:
        """False if nobody signs in with this email. Their sign-ins end too."""
        with self.lock:
            users = self.load_users()
            if users.pop(email, None) is None:
                return False
            self._save(users)
        for cookie, person in list(self.signed_in.items()):
            if person["email"] == email:
                self.sign_out(cookie)
        return True

    def _save(self, users: dict) -> None:
        """Write a temporary file first, so a reader never sees half a file."""
        self.users_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.users_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(users, indent=2))
        temporary.chmod(0o600)  # only this computer's user may read it
        temporary.replace(self.users_path)

    def must_wait(self) -> bool:
        """True after too many wrong passwords in the last minute."""
        now = time.time()
        self.wrong_tries = [tried for tried in self.wrong_tries if now - tried < WAIT_SECONDS]
        return len(self.wrong_tries) >= WRONG_TRIES

    def check(self, email: str, password: str) -> str | None:
        """The person's name if the email and password match, else None."""
        user = self.load_users().get(email.strip().lower())
        # An unknown email is checked against a made-up user, so it takes as long as a known one.
        # The made-up user's saved password is empty, so it never matches.
        salt, saved = (user["salt"], user["password"]) if user else ("00", "")
        if hmac.compare_digest(scramble(password, salt), saved):
            return user["name"]
        self.wrong_tries.append(time.time())
        return None

    def sign_in(self, email: str, name: str) -> str:
        """Returns the value to keep in the browser's cookie."""
        cookie = secrets.token_urlsafe(32)
        self.signed_in[cookie] = {
            "email": email.strip().lower(),
            "name": name,
            "ends": time.time() + SIGNED_IN_HOURS * 3600,
        }
        return cookie

    def sign_out(self, cookie: str | None) -> None:
        self.signed_in.pop(cookie, None)

    def who(self, cookie: str | None) -> dict | None:
        """The signed-in person for this cookie as {"email", "name", "role"}, or None."""
        person = self.signed_in.get(cookie)
        if person is None:
            return None
        user = self.load_users().get(person["email"])
        if time.time() > person["ends"] or user is None:  # out of time, or removed by an admin
            self.sign_out(cookie)
            return None
        return {"email": person["email"], "name": person["name"], "role": role_of(user)}


def new_user(name: str, password: str, role: str) -> dict:
    # Random, so the same password never scrambles the same way twice.
    salt = secrets.token_hex(16)
    return {"name": name.strip(), "salt": salt, "password": scramble(password, salt), "role": role}


def role_of(user: dict) -> str:
    return user.get("role", OLD_USER_ROLE)
