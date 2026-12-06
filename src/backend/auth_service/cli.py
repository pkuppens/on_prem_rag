"""Create the first administrator, outside the web application.

    uv run create-admin alice            # asks for the password
    ADMIN_PASSWORD=... uv run create-admin alice

Registration only gives the role ``user`` and the admin routes need ``admin``, so the first administrator has to be made
here, on the machine that holds the auth database. An existing user is promoted and keeps the password.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from .database import SessionLocal, init_db
from .main import get_password_hash
from .models import User
from .roles import parse_roles


def create_admin(username: str, password: str | None, email: str | None = None) -> str:
    """Make ``username`` an administrator; return what was done."""
    init_db()
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).first()
        if user:
            roles = parse_roles(user.roles or "")
            if "admin" not in roles:
                user.roles = ",".join([r for r in roles if r != "user"] + ["admin"])
            db.commit()
            return f"{username} is now an administrator"
        if not password:
            raise SystemExit("A new user needs a password")
        db.add(User(username=username, email=email, password_hash=get_password_hash(password), roles="admin"))
        db.commit()
        return f"Created administrator {username}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create or promote an administrator")
    parser.add_argument("username")
    parser.add_argument("--email")
    args = parser.parse_args(argv)
    password = os.getenv("ADMIN_PASSWORD")
    if not password and sys.stdin.isatty():
        password = getpass.getpass("Password (leave empty to promote an existing user): ") or None
    print(create_admin(args.username, password, args.email))
