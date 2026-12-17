"""Local operator entry points."""

import argparse
import os
import sqlite3
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from .server import make_server
from .store import Store
from .workflow import Problem


def main():
    parser = argparse.ArgumentParser(description="ACP Core · local collaboration board")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="open a temporary workspace with three demo identities")
    serve = commands.add_parser("serve", help="serve a persistent local workspace")
    member = commands.add_parser("member", help="add a person and print a new private token")
    rotate = commands.add_parser("rotate", help="replace a person's token and revoke their agent grants")
    for command in (serve, member, rotate):
        command.add_argument("--db", type=Path, required=True, help="path to the private SQLite file")
    for command in (serve, demo):
        command.add_argument("--port", type=int, default=8765, help="use 0 for a free port")
    for command in (member, rotate):
        command.add_argument("name", help="lowercase handle")
    member.add_argument("--role", choices=("member", "reviewer"), default="member")
    member.add_argument("--skill", action="append", default=[])
    member.add_argument("--repo", action="append", default=[])
    args = parser.parse_args()
    if os.name == "posix":
        os.umask(0o077)
    try:
        if args.command == "member":
            print(Store(args.db).add_member(args.name, args.role, skills=args.skill, repos=args.repo))
            return
        if args.command == "rotate":
            print(Store(args.db).rotate(args.name))
            return
        if not 0 <= args.port <= 65535:
            parser.error("Choose a port between 0 and 65535")
        temporary = args.command == "demo"
        with TemporaryDirectory() if temporary else nullcontext() as directory:
            db = Path(directory) / "demo.sqlite3" if temporary else args.db
            with make_server(db, args.port, demo=temporary) as server:
                url = f"http://127.0.0.1:{server.server_port}/"
                if temporary:
                    print(
                        "Private demo link. Anyone with it can switch roles. Ctrl+C discards this workspace."
                    )
                    url += f"#demo={server.demo_key}"
                print(url, flush=True)
                server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (Problem, OSError, sqlite3.Error) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
