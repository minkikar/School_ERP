"""Work done outside a request. The API puts a message on Redis; the worker container runs it."""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.brokers.stub import StubBroker
from sqlalchemy import or_, select

import app.models  # noqa: F401
from app.core.config import settings
from app.core.db import platform_session, tenant_session
from app.integrations.messaging import messenger

log = logging.getLogger("satrika.jobs")
broker: dramatiq.Broker = StubBroker() if settings.is_test else RedisBroker(url=settings.redis_url, namespace="satrika-jobs")
dramatiq.set_broker(broker)
MAX_ATTEMPTS = 5


@dramatiq.actor(max_retries=5, min_backoff=5_000, time_limit=60_000)
def send_email(recipient: str, subject: str, body: str) -> None:
    result = messenger("email").send(recipient, subject, body)
    if result.status == "failed":
        raise RuntimeError(f"Email not accepted: {result.error}")


@dramatiq.actor(max_retries=3, min_backoff=10_000, time_limit=300_000)
def deliver(tenant_id: str) -> None:
    """Send a school's queued messages in small batches, so one bad address can't hold up the rest."""
    while send_batch(uuid.UUID(tenant_id)):
        pass


def send_batch(tenant_id: uuid.UUID, size: int = 25) -> int:
    from app.modules.communication.models import Delivery

    with tenant_session(tenant_id) as db:
        now = datetime.now(UTC)
        rows = list(db.scalars(select(Delivery).where(Delivery.status == "queued", or_(
            Delivery.next_attempt_at.is_(None), Delivery.next_attempt_at <= now))
            .order_by(Delivery.created_at).limit(size).with_for_update(skip_locked=True)))
        for row in rows:
            result = messenger(row.channel).send(row.recipient, row.subject, row.body)
            row.attempts, row.provider, row.error = row.attempts + 1, result.provider, result.error
            if result.status != "failed":
                row.status, row.sent_at = result.status, now
            elif row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
            else:
                row.next_attempt_at = now + timedelta(minutes=2 ** row.attempts)
        return len(rows)


@dramatiq.actor(max_retries=0, time_limit=900_000)
def run_job(job_id: str, tenant_id: str) -> None:
    """Runs a BackgroundJob, keeping its progress and any error visible to the person who started it."""
    from app.modules.documents.bulk import HANDLERS
    from app.modules.tenancy.models import BackgroundJob

    tenant = uuid.UUID(tenant_id)
    with tenant_session(tenant) as db:
        job = db.get(BackgroundJob, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        job.status, kind, params = "running", job.kind, dict(job.params)
    try:
        with tenant_session(tenant) as db:
            job = db.get_one(BackgroundJob, uuid.UUID(job_id))
            HANDLERS[kind](db, job, params)
            job.status, job.done = "done", job.total
    except Exception as exc:
        log.exception("Background job %s failed", kind)
        with tenant_session(tenant) as db:
            job = db.get_one(BackgroundJob, uuid.UUID(job_id))
            job.status, job.message = "failed", (getattr(exc, "message", "") or "The job stopped unexpectedly. It was logged.")[:300]


def each_school(task: Callable[[Any], Any], name: str) -> None:
    """Run a task for every active school in its own transaction. One failure doesn't stop the others."""
    from app.modules.tenancy.models import Tenant

    with platform_session() as db:
        ids = list(db.scalars(select(Tenant.id).where(Tenant.status == "active")))
    for tenant_id in ids:
        try:
            with tenant_session(tenant_id) as db:
                task(db)
        except Exception:
            log.exception("%s failed for school %s", name, tenant_id)


@dramatiq.actor(max_retries=1, time_limit=55_000)
def every_minute() -> None:
    from app.modules.communication.announcements import publish_due
    from app.modules.lms.quizzes import close_expired

    each_school(close_expired, "Closing expired attempts")
    each_school(publish_due, "Publishing scheduled circulars")


@dramatiq.actor(max_retries=1, time_limit=1_800_000)
def nightly() -> None:
    from app.modules.communication.complaints import escalate_overdue
    from app.modules.fees.service import apply_late_fees, expire_orders, remind_dues
    from app.modules.library.service import remind_loans
    from app.modules.lms.assignments import remind_deadlines
    from app.modules.platform.service import roll_subscriptions
    from app.modules.platform.usage import snapshot

    today = date.today()
    with platform_session() as db:
        log.info("Subscriptions: %s", roll_subscriptions(db, today))
    for task, name in ((lambda db: apply_late_fees(db, today), "Late fees"), (lambda db: remind_dues(db, today), "Fee reminders"),
                       (expire_orders, "Expiring payment orders"), (lambda db: remind_loans(db, today), "Library reminders"),
                       (lambda db: escalate_overdue(db, today), "Complaint escalation"), (remind_deadlines, "Assignment reminders")):
        each_school(task, name)
    snapshot(today)


@dramatiq.actor(max_retries=1, time_limit=300_000)
def retry_deliveries() -> None:
    """Picks up messages whose first attempt failed, or whose queue message was lost."""
    from app.modules.communication.models import Delivery

    with platform_session() as db:
        waiting = list(db.scalars(select(Delivery.tenant_id).where(
            Delivery.status == "queued", Delivery.next_attempt_at <= datetime.now(UTC) - timedelta(minutes=1)).distinct()))
    for tenant_id in waiting:
        deliver.send(str(tenant_id))
