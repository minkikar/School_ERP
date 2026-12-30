"""The one place that tells people things: in the app, and by email, SMS, WhatsApp or push."""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from app.core.db import after_commit
from app.core.model import uuid7
from app.modules.communication.models import Delivery, Notification, NotificationPreference
from app.modules.identity.models import User
from app.modules.people.models import Guardian, Student, StudentGuardian
from app.modules.tenancy.models import Tenant

# kind: (label, channels used unless the person chooses otherwise)
KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "absence": ("Absence alerts", ("email", "sms")),
    "homework": ("Homework", ()),
    "assignment_due": ("Assignment deadlines", ()),
    "assignment_graded": ("Graded work", ()),
    "exam_schedule": ("Exam schedules", ("email",)),
    "exam_result": ("Results", ("email", "sms")),
    "fee_reminder": ("Fee reminders", ("email", "sms")),
    "payment_receipt": ("Payment receipts", ("email",)),
    "announcement": ("Circulars", ("email",)),
    "timetable_change": ("Timetable changes", ()),
    "leave_decision": ("Leave decisions", ("email",)),
    "meeting": ("Meetings", ("email",)),
    "message": ("Messages", ("email",)),
    "complaint": ("Complaints", ("email",)),
    "library": ("Library", ()),
    "admission": ("Admissions", ("email",)),
    "approval": ("Waiting for your approval", ()),
    "general": ("Everything else", ()),
}
DEFAULT_CHANNELS = {"email": True, "sms": False, "whatsapp": False, "push": False}


def enabled_channels(db: Session) -> set[str]:
    settings = db.scalar(select(Tenant.settings).where(Tenant.id == db.info["tenant_id"])) or {}
    return {name for name, on in (DEFAULT_CHANNELS | settings.get("channels", {})).items() if on}


def queue_deliveries(db: Session, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    from app import jobs

    tenant_id = db.info["tenant_id"]
    now = datetime.now(UTC)
    db.execute(insert(Delivery), [{"id": uuid7(), "tenant_id": tenant_id, "status": "queued", "provider": "", "attempts": 0,
                                   "error": "", "next_attempt_at": now, "notification_id": None, "subject": "", **r} for r in rows])
    if not db.info.get("delivery_queued"):
        db.info["delivery_queued"] = True
        after_commit(db, lambda: jobs.deliver.send(str(tenant_id)))


def notify(db: Session, user_ids: Iterable[uuid.UUID | None], kind: str, title: str, body: str = "", link: str = "", *,
           student_id: uuid.UUID | None = None, announcement_id: uuid.UUID | None = None,
           channels: Iterable[str] | None = None) -> int:
    """Creates in-app notifications, and queues the channels both the school and the person allow."""
    people = {u for u in user_ids if u}
    if not people:
        return 0
    tenant_id = db.info["tenant_id"]
    rows = [{"id": uuid7(), "tenant_id": tenant_id, "user_id": u, "kind": kind, "title": title[:200], "body": body[:1000],
             "link": link, "student_id": student_id, "announcement_id": announcement_id} for u in people]
    db.execute(insert(Notification), rows)
    wanted = set(channels if channels is not None else KINDS[kind][1]) & enabled_channels(db)
    if not wanted:
        return len(rows)
    chosen = dict(db.execute(select(NotificationPreference.user_id, NotificationPreference.channels).where(
        NotificationPreference.kind == kind, NotificationPreference.user_id.in_(people))).tuples().all())
    contacts = {row.id: row for row in db.execute(select(User.id, User.email, User.phone).where(User.id.in_(people)))}
    deliveries = []
    for row in rows:
        contact = contacts.get(row["user_id"])
        if contact is None:
            continue
        allowed = wanted & set(chosen[row["user_id"]]) if row["user_id"] in chosen else wanted
        for channel in allowed:
            recipient = contact.email if channel == "email" else contact.phone
            if recipient:
                deliveries.append({"notification_id": row["id"], "channel": channel, "recipient": recipient,
                                   "subject": title[:200], "body": body or title})
    queue_deliveries(db, deliveries)
    return len(rows)


def families(db: Session, student_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[Any]]:
    """Guardians of each student: rows with guardian id, user_id, email and phone."""
    found: dict[uuid.UUID, list[Any]] = {}
    query = (select(StudentGuardian.student_id, Guardian.id, Guardian.user_id, Guardian.email, Guardian.phone, Guardian.full_name)
             .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
             .where(StudentGuardian.student_id.in_(set(student_ids)), Guardian.deleted_at.is_(None)))
    for row in db.execute(query):
        found.setdefault(row.student_id, []).append(row)
    return found


def notify_families(db: Session, student_ids: Iterable[uuid.UUID], kind: str, title: str, body: str = "", link: str = "", *,
                    include_students: bool = False, channels: Iterable[str] | None = None,
                    announcement_id: uuid.UUID | None = None) -> int:
    """One message about each child. Guardians without an account still get the email or SMS."""
    ids = set(student_ids)
    guardians = families(db, ids)
    students = {s.id: s for s in db.execute(select(Student.id, Student.full_name, Student.user_id).where(Student.id.in_(ids)))}
    wanted = set(channels if channels is not None else KINDS[kind][1]) & enabled_channels(db)
    count, loose = 0, []
    for student_id, student in students.items():
        filled_title, filled_body = title.replace("{student}", student.full_name), body.replace("{student}", student.full_name)
        users = [g.user_id for g in guardians.get(student_id, []) if g.user_id]
        if include_students and student.user_id:
            users.append(student.user_id)
        count += notify(db, users, kind, filled_title, filled_body, link, student_id=student_id, channels=channels,
                        announcement_id=announcement_id)
        for guardian in guardians.get(student_id, []):
            if guardian.user_id:
                continue
            for channel in wanted:
                if recipient := (guardian.email if channel == "email" else guardian.phone):
                    loose.append({"channel": channel, "recipient": recipient, "subject": filled_title[:200], "body": filled_body or filled_title})
                    count += 1
    queue_deliveries(db, loose)
    return count


def users_with_permission(db: Session, permission: str) -> list[uuid.UUID]:
    """Who to tell when something needs a decision."""
    return list(db.scalars(text(
        "SELECT DISTINCT m.user_id FROM memberships m JOIN membership_roles mr ON mr.membership_id = m.id "
        "JOIN role_permissions rp ON rp.role_id = mr.role_id WHERE rp.permission = :p AND m.status = 'active'"), {"p": permission}))
