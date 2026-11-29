"""Staff account administration (no sign-up / password reset screens by design).

Usage (from /backend):
    python -m app.users create <username> --role hr_reviewer|ie_admin [--full-name "..."]
    python -m app.users set-password <username>
    python -m app.users deactivate <username>
    python -m app.users list

The password is read interactively, or from the DSS_PASSWORD environment variable for scripts.
"""
import argparse
import getpass
import os
import sys

from sqlalchemy import select

from . import audit
from .auth import hash_password
from .database import SessionLocal
from .db_migrate import upgrade_to_head
from .models import User, UserRole


def _password() -> str:
    pw = os.getenv("DSS_PASSWORD")
    if pw:
        return pw
    pw = getpass.getpass("Password: ")
    if pw != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match")
    return pw


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Manage staff accounts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("username")
    c.add_argument("--role", required=True, choices=[r.value for r in UserRole])
    c.add_argument("--full-name")
    for name in ("set-password", "deactivate"):
        sub.add_parser(name).add_argument("username")
    sub.add_parser("list")
    args = ap.parse_args(argv)

    upgrade_to_head()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == getattr(args, "username", None)))
        if args.cmd == "list":
            for u in db.scalars(select(User).order_by(User.username)):
                print(f"{u.username:20} {u.role.value:12} {'active' if u.is_active else 'deactivated'}")
            return
        if args.cmd == "create":
            if user:
                sys.exit(f"User {args.username} already exists")
            try:
                user = User(username=args.username, full_name=args.full_name, role=UserRole(args.role),
                            password_hash=hash_password(_password()))
            except ValueError as e:
                sys.exit(str(e))
            db.add(user)
            db.flush()
            audit.record(db, entity_type="user", entity_id=user.id, action="user_created",
                         actor="cli", after={"username": user.username, "role": user.role.value})
        elif user is None:
            sys.exit(f"User {args.username} not found")
        elif args.cmd == "set-password":
            try:
                user.password_hash = hash_password(_password())
            except ValueError as e:
                sys.exit(str(e))
            audit.record(db, entity_type="user", entity_id=user.id, action="password_changed", actor="cli")
        elif args.cmd == "deactivate":
            user.is_active = False
            audit.record(db, entity_type="user", entity_id=user.id, action="user_deactivated", actor="cli")
        db.commit()
        print(f"{args.cmd}: {args.username} ok")


if __name__ == "__main__":
    main()
