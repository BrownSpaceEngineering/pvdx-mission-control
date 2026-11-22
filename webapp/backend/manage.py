from __future__ import annotations

import argparse
import getpass
import sys

import auth
import db
from settings import load_settings


def _password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        raise ValueError("Passwords don't match")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage PVDX mission control team accounts.")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("create-user", "set-password"):
        p = sub.add_parser(action)
        p.add_argument("username")
        p.add_argument("--password-stdin", action="store_true")
    for action in ("disable-user", "enable-user"):
        sub.add_parser(action).add_argument("username")
    sub.add_parser("list-users")
    args = parser.parse_args(argv)

    settings = load_settings()
    db.init(settings.db_path)
    try:
        with db.connection(settings.db_path) as conn:
            if args.action == "create-user":
                auth.create_user(conn, args.username, _password(args.password_stdin), db.utcnow())
                print(f"Created team user {auth.normalize_username(args.username)}")
            elif args.action == "set-password":
                auth.set_password(conn, args.username, _password(args.password_stdin))
                print("Password changed; existing sessions were logged out")
            elif args.action in ("disable-user", "enable-user"):
                auth.set_disabled(conn, args.username, args.action == "disable-user")
                print(f"{args.action.split('-')[0].capitalize()}d {auth.normalize_username(args.username)}")
            else:
                for row in auth.list_users(conn):
                    status = "disabled" if row["disabled"] else "active"
                    print(f"{row['username']:<32} {row['role']:<6} {status:<8} created {row['created_at']}")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
