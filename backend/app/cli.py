"""Maintenance commands: python -m app.cli prepare | seed | create-owner"""

import argparse
import getpass
import io
import logging
import sys
from pathlib import Path

from alembic.config import Config
from sqlalchemy import select

import app.models  # noqa: F401
from alembic import command
from app.core.config import settings
from app.core.db import platform_session

log = logging.getLogger("satrika.cli")


def migrate(url: str | None = None) -> None:
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.attributes |= {"url": url or settings.owner_database_url, "quiet": True}
    command.upgrade(config, "head")


def load_base_data() -> None:
    """Board profiles are refreshed on every start. Plans are only created once, then owned by the console."""
    from app.modules.academics.boards import BOARDS, REVIEWED
    from app.modules.academics.models import Board
    from app.modules.academics.rules import Rules
    from app.modules.platform.models import Plan
    from app.modules.platform.service import STARTING_PLANS

    with platform_session() as db:
        existing = {b.code: b for b in db.scalars(select(Board))}
        for position, data in enumerate(BOARDS):
            for group in data["groups"]:
                Rules.model_validate(group["rules"])
            board = existing.get(data["code"]) or Board(code=data["code"])
            for name, value in data.items():
                setattr(board, name, value)
            board.position, board.reviewed_on = position, REVIEWED
            db.add(board)
        if db.scalar(select(Plan.id).limit(1)) is None:
            db.add_all(Plan(**data) for data in STARTING_PLANS)


def prepare() -> None:
    from app.core.storage import ensure_bucket

    migrate()
    load_base_data()
    ensure_bucket()
    print("Database, base data and storage are ready.")


def create_owner(email: str, name: str) -> None:
    from app.core.security import check_password_strength, hash_password
    from app.modules.identity.models import User

    password = getpass.getpass("Password for the platform owner: ")
    check_password_strength(password, email, name)
    with platform_session() as db:
        db.add(User(email=email.lower(), full_name=name, password_hash=hash_password(password), platform_role="owner"))
    print(f"Created platform owner {email}.")


def files_backup(target: Path) -> None:
    """Every stored file in one tar, named by its storage key."""
    import tarfile

    from app.core import storage

    count = 0
    partial = target.with_suffix(".partial")
    with tarfile.open(partial, "w") as tar:
        for item in storage.client.list_objects(settings.s3_bucket, recursive=True):
            body = storage.read(item.object_name)
            entry = tarfile.TarInfo(item.object_name)
            entry.size = len(body)
            tar.addfile(entry, io.BytesIO(body))
            count += 1
    partial.rename(target)
    print(f"{count} files saved to backups/{target.name}.")


def files_restore(source: Path) -> None:
    """Puts back files that are missing. Never overwrites or deletes one."""
    import tarfile

    from app.core import storage

    have = {o.object_name for o in storage.client.list_objects(settings.s3_bucket, recursive=True)}
    count = 0
    with tarfile.open(source) as tar:
        for entry in tar:
            if entry.isfile() and entry.name not in have and (stream := tar.extractfile(entry)):
                storage.client.put_object(settings.s3_bucket, entry.name, stream, entry.size)
                count += 1
    print(f"{count} missing files put back, {len(have)} were already there.")


def web_names() -> None:
    """The names the web app may use, as TypeScript. A misspelt permission or register then fails the build."""
    import app.main  # noqa: F401  (registers every module)
    from app.core.crud import LABELS, RESOURCES
    from app.core.permissions import ALL_PERMISSIONS, FEATURES

    print("// Written by `python -m app.cli web-names`. Do not edit by hand.")
    for name, values in (("Permission", ALL_PERMISSIONS), ("Feature", FEATURES), ("RegisterKey", RESOURCES), ("LookupTable", LABELS)):
        print(f"export type {name} =\n" + "\n".join(f'  | "{value}"' for value in sorted(values)) + ";")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="satrika")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="Apply migrations, load base data, create the storage bucket")
    seed = commands.add_parser("seed", help="Add the fictional demo schools")
    seed.add_argument("--reset", action="store_true", help="Delete and recreate the demo schools only")
    for name, text in (("files-backup", "Save every stored file to a tar"), ("files-restore", "Put back stored files that are missing")):
        commands.add_parser(name, help=text).add_argument("path", type=Path)
    commands.add_parser("web-names", help="Print the TypeScript names used by the web app")
    owner = commands.add_parser("create-owner", help="Create a platform owner account")
    owner.add_argument("email")
    owner.add_argument("name")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare()
    elif args.command == "seed":
        from app.seed.demo import run

        run(reset=args.reset)
    elif args.command == "files-backup":
        files_backup(args.path)
    elif args.command == "files-restore":
        files_restore(args.path)
    elif args.command == "web-names":
        web_names()
    elif args.command == "create-owner":
        create_owner(args.email, args.name)


if __name__ == "__main__":
    sys.exit(main())
