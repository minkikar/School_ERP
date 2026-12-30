"""Database sessions.

Two engines, two database roles:

* ``tenant_session`` uses ``satrika_app``. Row-level security applies, and with no tenant set every
  school-owned table looks empty.
* ``platform_session`` uses ``satrika_platform``, which bypasses row-level security. Only sign-in, the
  platform console and background jobs may use it.
"""

import logging
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.model import TenantEntity

log = logging.getLogger("satrika.db")

app_engine = create_engine(settings.app_database_url, pool_size=10, max_overflow=5, pool_pre_ping=True)
platform_engine = create_engine(settings.platform_database_url, pool_size=5, max_overflow=5, pool_pre_ping=True)


class ScopedSession(Session):
    pass


_tenant_maker = sessionmaker(app_engine, class_=ScopedSession, expire_on_commit=False)
_platform_maker = sessionmaker(platform_engine, class_=ScopedSession, expire_on_commit=False)

# Transaction-local (third argument true): the value disappears at commit or rollback, so a pooled
# connection can never carry one school's scope into the next request.
_SET_SCOPE = text("SELECT set_config('app.tenant_id', :tenant, true)")


@event.listens_for(ScopedSession, "after_begin")
def _apply_scope(session: Session, _transaction: Any, connection: Any) -> None:
    if tenant_id := session.info.get("tenant_id"):
        connection.execute(_SET_SCOPE, {"tenant": str(tenant_id)})


@event.listens_for(ScopedSession, "before_flush")
def _stamp_tenant(session: Session, _context: Any, _instances: Any) -> None:
    tenant_id = session.info.get("tenant_id")
    for obj in session.new:
        if not isinstance(obj, TenantEntity):
            continue
        if obj.tenant_id is None:
            if tenant_id is None:
                raise RuntimeError(f"{type(obj).__name__} was added without a school scope")
            obj.tenant_id = tenant_id
        elif tenant_id is not None and obj.tenant_id != tenant_id:
            raise RuntimeError(f"{type(obj).__name__} belongs to a different school")


def after_commit(session: Session, callback: Callable[[], None]) -> None:
    """Run ``callback`` only once the data it depends on is really committed."""
    session.info.setdefault("after_commit", []).append(callback)


def _run_callbacks(session: Session) -> None:
    for callback in session.info.pop("after_commit", []):
        try:
            callback()
        except Exception:
            log.exception("After-commit callback failed")


@contextmanager
def _unit_of_work(session: Session) -> Iterator[Session]:
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
    _run_callbacks(session)


def tenant_session(tenant_id: uuid.UUID) -> Any:
    return _unit_of_work(_tenant_maker(info={"tenant_id": tenant_id}))


def platform_session(tenant_id: uuid.UUID | None = None) -> Any:
    return _unit_of_work(_platform_maker(info={"tenant_id": tenant_id}))


def forget_connections() -> None:
    """For a forked child process, which must open its own connections instead of sharing its parent's."""
    app_engine.dispose(close=False)
    platform_engine.dispose(close=False)
