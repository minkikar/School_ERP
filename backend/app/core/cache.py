"""Redis helpers: cached request context, rate limits and short locks."""

import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import redis

from app.core.config import settings
from app.core.errors import AppError, conflict

log = logging.getLogger("satrika.cache")
client: redis.Redis = redis.Redis.from_url(
    settings.redis_url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2, health_check_interval=30)


def get_json(key: str) -> Any | None:
    try:
        raw = client.get(key)
    except redis.RedisError:
        log.warning("Redis unavailable while reading %s", key.split(":")[0])
        return None
    return json.loads(raw) if raw else None  # type: ignore[arg-type]


def set_json(key: str, value: Any, seconds: int) -> None:
    try:
        client.set(key, json.dumps(value, default=str), ex=seconds)
    except redis.RedisError:
        log.warning("Redis unavailable while writing %s", key.split(":")[0])


def forget(*keys: str) -> None:
    try:
        if keys:
            client.delete(*keys)
    except redis.RedisError:
        log.warning("Redis unavailable while deleting cached values")


def tenant_version(tenant_id: uuid.UUID | str | None) -> str:
    try:
        return str(client.get(f"tenant-version:{tenant_id}") or "0")
    except redis.RedisError:
        return "unavailable"


def bump_tenant(tenant_id: uuid.UUID | str) -> None:
    """Drop every cached permission set for a school after its roles, plan or status change."""
    client.incr(f"tenant-version:{tenant_id}")


def limit(bucket: str, subject: str, allowed: int, seconds: int) -> None:
    """Fixed-window limit. Fails open if Redis is down so that sign-in still works."""
    key = f"limit:{bucket}:{subject}"
    try:
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, seconds, nx=True)
        used = pipe.execute()[0]
    except redis.RedisError:
        log.warning("Rate limit %s skipped because Redis is unavailable", bucket)
        return
    if used > allowed:
        minutes = max(1, round(seconds / 60))
        raise AppError(429, "too_many_requests", f"Too many attempts. Try again in about {minutes} min.")


def reset_limit(bucket: str, subject: str) -> None:
    forget(f"limit:{bucket}:{subject}")


@contextmanager
def lock(name: str, seconds: int = 60) -> Iterator[None]:
    """Stops two people running the same long job, such as payroll, at once."""
    token = uuid.uuid4().hex
    if not client.set(f"lock:{name}", token, nx=True, ex=seconds):
        raise conflict("This is already being processed. Wait for it to finish.", "busy")
    try:
        yield
    finally:
        if client.get(f"lock:{name}") == token:
            client.delete(f"lock:{name}")
