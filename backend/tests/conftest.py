"""Each test process gets its own database, cloned from a migrated template, and its own Redis database.

The template is rebuilt only when the migrations or base data change, so a normal run starts in a second.
"""

import hashlib
import os
from pathlib import Path

import psycopg
import pytest

SLOT = int(os.environ.get("TEST_SLOT", "0")) * 4 + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw") or 0)
DATABASE, TEMPLATE = f"satrika_test_{SLOT}", "satrika_test_template"
ROOT = Path(__file__).resolve().parent.parent

for key in ("APP_DATABASE_URL", "PLATFORM_DATABASE_URL", "OWNER_DATABASE_URL"):
    os.environ[key] = f"{os.environ[key].rsplit('/', 1)[0]}/{DATABASE}"
os.environ["REDIS_URL"] = f"{os.environ['REDIS_URL'].rsplit('/', 1)[0]}/{4 + SLOT % 12}"
os.environ["S3_BUCKET"] = "satrika-test"
os.environ["ENVIRONMENT"] = "test"


def _fingerprint() -> str:
    files = [*sorted((ROOT / "alembic" / "versions").glob("*.py")), ROOT / "app/core/rls.py", ROOT / "app/modules/academics/boards.py", ROOT / "app/modules/platform/service.py"]
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:16]


def _prepare_database() -> None:
    admin = os.environ["POSTGRES_ADMIN_URL"].replace("+psycopg", "")
    with psycopg.connect(admin, autocommit=True) as db:
        db.execute("SELECT pg_advisory_lock(778899)")
        current = db.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s", (TEMPLATE,)).fetchone()
        if current is None or current[0] != _fingerprint():
            db.execute(f"DROP DATABASE IF EXISTS {TEMPLATE} WITH (FORCE)")
            db.execute(f"CREATE DATABASE {TEMPLATE} OWNER satrika_owner")
            with psycopg.connect(admin.rsplit("/", 1)[0] + f"/{TEMPLATE}", autocommit=True) as fresh:
                fresh.execute("ALTER SCHEMA public OWNER TO satrika_owner; GRANT USAGE ON SCHEMA public TO satrika_app, satrika_platform; CREATE EXTENSION pg_trgm; CREATE EXTENSION btree_gist")
            _migrate_template()
            db.execute(f"COMMENT ON DATABASE {TEMPLATE} IS '{_fingerprint()}'")
        db.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        db.execute(f"CREATE DATABASE {DATABASE} TEMPLATE {TEMPLATE} OWNER satrika_owner")
        db.execute("SELECT pg_advisory_unlock(778899)")


def _migrate_template() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import cli
    from app.core import db as database

    def url(key: str) -> str:
        return f"{os.environ[key].rsplit('/', 1)[0]}/{TEMPLATE}"

    cli.migrate(url("OWNER_DATABASE_URL"))
    engine = create_engine(url("PLATFORM_DATABASE_URL"))
    original, database._platform_maker = database._platform_maker, sessionmaker(engine, class_=database.ScopedSession, expire_on_commit=False)
    try:
        cli.load_base_data()
    finally:
        database._platform_maker = original
        engine.dispose()


_prepare_database()

from app.core import cache, storage  # noqa: E402

cache.client.flushdb()
storage.ensure_bucket()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _clear_limits():
    """Rate limits are tested on purpose in one place, and must not leak into other tests."""
    yield
    for key in cache.client.scan_iter("limit:*"):
        cache.client.delete(key)


@pytest.fixture(scope="module")
def school(client):
    from tests.world import School

    return School(client, "Nilgiri Valley School")


@pytest.fixture(scope="module")
def other(client):
    from tests.world import School

    return School(client, "Coral Coast Academy")
