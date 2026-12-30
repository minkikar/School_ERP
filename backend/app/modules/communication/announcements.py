import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, invalid, not_found
from app.modules.academics.models import Section
from app.modules.academics.service import assigned_sections, current_year
from app.modules.communication.models import Announcement
from app.modules.communication.service import notify, notify_families, users_with_permission
from app.modules.people.models import Employee, Enrolment, Student


def sections_for(db: Session, audience: dict[str, Any]) -> set[uuid.UUID] | None:
    """None means the whole school."""
    chosen = {uuid.UUID(s) for s in audience.get("section_ids", [])}
    if classes := audience.get("class_ids"):
        chosen |= set(db.scalars(select(Section.id).where(Section.class_id.in_([uuid.UUID(c) for c in classes]))))
    return chosen or None


def students_for(db: Session, audience: dict[str, Any]) -> list[uuid.UUID]:
    query = select(Enrolment.student_id).where(Enrolment.academic_year_id == current_year(db).id, Enrolment.status == "enrolled")
    sections = sections_for(db, audience)
    return list(db.scalars(query if sections is None else query.where(Enrolment.section_id.in_(sections))))


def check(db: Session, ctx: Ctx, values: dict[str, Any]) -> None:
    audience = values["audience"]
    if not audience["audience"]:
        raise invalid("Choose who should receive this.", audience="This is required.")
    if ctx.scope != "school":
        sections = sections_for(db, audience)
        if "staff" in audience["audience"] or sections is None or sections - assigned_sections(db, ctx.employee_id):
            raise invalid("Teachers can write to their own sections only.", audience="Choose sections you teach.")
    if values.get("publish_at") and values["publish_at"] <= datetime.now(UTC):
        raise invalid("Choose a later time, or publish now.", publish_at="Already passed.")


def send(db: Session, row: Announcement) -> None:
    """Deliver to everyone in the audience. Someone who is both a parent and staff gets it once."""
    who, count = set(row.audience.get("audience", [])), 0
    link = "/notices"
    if "staff" in who:
        count += notify(db, db.scalars(select(Employee.user_id).where(Employee.status != "left", Employee.deleted_at.is_(None))), "announcement", row.title, row.body[:900], link, announcement_id=row.id, channels=row.channels)
    if who & {"parents", "students"}:
        students = students_for(db, row.audience)
        if "parents" in who:
            count += notify_families(db, students, "announcement", row.title.replace("{", "(").replace("}", ")"), row.body[:900].replace("{", "(").replace("}", ")"), link, include_students="students" in who,
                                     channels=row.channels, announcement_id=row.id)
        else:
            count += notify(db, db.scalars(select(Student.user_id).where(Student.id.in_(students))), "announcement", row.title, row.body[:900], link, announcement_id=row.id, channels=row.channels)
    row.status, row.published_at, row.recipients = "published", datetime.now(UTC), count
    db.flush()


def submit(db: Session, ctx: Ctx, row: Announcement) -> Announcement:
    """Publishes, schedules, or sends for approval, depending on the school's setting."""
    from app.modules.tenancy.router import school_settings

    if row.status not in ("draft", "returned"):
        raise conflict("This circular has already been sent.")
    if school_settings(db)["circulars_need_approval"] and not ctx.can("communication.approve"):
        row.status = "pending"
        notify(db, users_with_permission(db, "communication.approve"), "approval", f"Circular to approve: {row.title}", f"From {ctx.name}", "/app/circulars")
    else:
        _release(db, ctx, row)
    audit(db, ctx, "communication.submit", "announcements", row.id, summary=f"“{row.title}” is {row.status}")
    db.flush()
    return row


def _release(db: Session, ctx: Ctx, row: Announcement) -> None:
    row.approved_by = ctx.user_id
    if row.publish_at and row.publish_at > datetime.now(UTC):
        row.status = "scheduled"
    else:
        send(db, row)


def decide(db: Session, ctx: Ctx, announcement_id: uuid.UUID, approve: bool, note: str) -> Announcement:
    row = db.scalars(select(Announcement).where(Announcement.id == announcement_id).with_for_update()).first()
    if row is None:
        raise not_found("Circular")
    if row.status != "pending":
        raise conflict("This circular is not waiting for approval.")
    if approve:
        _release(db, ctx, row)
    else:
        if not note:
            raise invalid("Say what should change.", note="This is required.")
        row.status, row.review_note = "returned", note
    notify(db, [row.author_id], "general", f"Circular {'approved' if approve else 'returned'}: {row.title}", note, "/app/circulars")
    audit(db, ctx, "communication.decide", "announcements", row.id, summary=f"“{row.title}” {'approved' if approve else 'returned'}")
    db.flush()
    return row


def publish_due(db: Session) -> int:
    rows = list(db.scalars(select(Announcement).where(Announcement.status == "scheduled", Announcement.publish_at <= func.now()).with_for_update(skip_locked=True)))
    for row in rows:
        send(db, row)
    return len(rows)
