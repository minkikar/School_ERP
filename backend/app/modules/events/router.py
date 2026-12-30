import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, invalid, not_found
from app.modules.academics.service import current_year, section_names
from app.modules.communication.service import notify_families
from app.modules.events.models import Achievement, EventRegistration, SchoolEvent
from app.modules.people.models import Enrolment, Student

router = APIRouter()
TAG = ["Events"]
R, W = "events.read", "events.write"
describe(SchoolEvent, lambda t: t.title, ("title",))


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Register(Body):
    student_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]


class Outcome(Body):
    status: Literal["registered", "attended", "absent", "withdrawn"]
    position: Annotated[str, Field(max_length=60)] = ""


def join(db: Session, event_id: uuid.UUID, student_ids: list[uuid.UUID], consent_by: uuid.UUID | None = None) -> int:
    """Registers students. The event is locked so its capacity holds."""
    event = db.scalars(select(SchoolEvent).where(SchoolEvent.id == event_id).with_for_update()).first()
    if event is None or event.status != "published":
        raise not_found("Event")
    if not event.registration_open:
        raise conflict("Registration for this event is closed.")
    rows = {r.student_id: r for r in db.scalars(select(EventRegistration).where(EventRegistration.event_id == event_id))}
    going = sum(r.status != "withdrawn" for r in rows.values())
    new = [s for s in dict.fromkeys(student_ids) if s not in rows or rows[s].status == "withdrawn"]
    if event.capacity and going + len(new) > event.capacity:
        raise conflict(f"Only {max(0, event.capacity - going)} places are left.", "event_full")
    for student_id in new:
        row = rows.get(student_id) or EventRegistration(event_id=event_id, student_id=student_id)
        row.status, row.consent_by = "registered", consent_by
        db.add(row)
    db.flush()
    return len(new)


@router.get("/events/{event_id}/registrations", tags=TAG, dependencies=[require(R)])
def registrations(event_id: uuid.UUID, db: Db) -> list[dict[str, Any]]:
    names, year = section_names(db), current_year(db)
    return [row_dict(r) | {"student": n, "section": names.get(s)} for r, n, s in db.execute(select(EventRegistration, Student.full_name, Enrolment.section_id).join(Student, Student.id == EventRegistration.student_id)
            .outerjoin(Enrolment, (Enrolment.student_id == Student.id) & (Enrolment.academic_year_id == year.id)).where(EventRegistration.event_id == event_id).order_by(Student.full_name))]


@router.post("/events/{event_id}/registrations", tags=TAG, status_code=201, dependencies=[require(W)])
def register_students(event_id: uuid.UUID, body: Register, db: Db, ctx: Member) -> dict[str, int]:
    count = join(db, event_id, body.student_ids)
    audit(db, ctx, "events.register", "school_events", event_id, summary=f"Registered {count} students")
    return {"registered": count}


@router.patch("/event-registrations/{registration_id}", tags=TAG, dependencies=[require(W)])
def set_outcome(registration_id: uuid.UUID, body: Outcome, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.get(EventRegistration, registration_id)
    if row is None:
        raise not_found("Registration")
    row.status, row.position = body.status, body.position
    audit(db, ctx, "events.outcome", "event_registrations", row.id, summary=f"Marked {body.status}")
    db.flush()
    return row_dict(row)


@router.post("/events/{event_id}/publish", tags=TAG, dependencies=[require(W)])
def publish(event_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    event = db.get(SchoolEvent, event_id)
    if event is None or event.status != "draft":
        raise conflict("Only a draft event can be published.")
    event.status = "published"
    students = db.scalars(select(Enrolment.student_id).where(Enrolment.academic_year_id == current_year(db).id, Enrolment.status == "enrolled"))
    notify_families(db, students, "general", event.title, f"{event.starts_at:%d %b %Y}. {event.venue}", "/family/events", include_students=True)
    audit(db, ctx, "events.publish", "school_events", event.id, summary=f"Published {event.title}")
    db.flush()
    return row_dict(event)


@router.get("/events/summary", tags=TAG, dependencies=[require(R)])
def summary(db: Db) -> list[dict[str, Any]]:
    counts = dict(db.execute(select(EventRegistration.event_id, func.count()).where(EventRegistration.status != "withdrawn").group_by(EventRegistration.event_id)).tuples().all())
    return [row_dict(e) | {"registered": counts.get(e.id, 0)} for e in db.scalars(select(SchoolEvent).order_by(SchoolEvent.starts_at.desc()).limit(100))]


def _event_rules(db: Session, ctx: Ctx, obj: SchoolEvent, values: dict[str, Any]) -> None:
    if obj.ends_at <= obj.starts_at:
        raise invalid("The event must end after it starts.", ends_at="Must be later.")


register(router, Resource("school_events", SchoolEvent, "Event", "/events", R, W, search=("title", "venue"), order="-starts_at", filters=("kind", "status"), before_save=_event_rules, columns=("title", "kind", "starts_at", "venue", "status")))
register(router, Resource("achievements", Achievement, "Achievement", "/achievements", "students.read", W, search=("title",), order="-awarded_on", filters=("category", "level"), columns=("student_id", "title", "category", "level", "awarded_on")))
