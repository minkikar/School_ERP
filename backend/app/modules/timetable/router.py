import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.export import pdf_response, render_pdf
from app.modules.academics.models import Section
from app.modules.academics.service import current_year, section_names, visible_sections
from app.modules.people.models import Employee
from app.modules.tenancy.models import Tenant
from app.modules.timetable import service
from app.modules.timetable.models import Period, Timetable, TimetableEntry

router = APIRouter()
TAG = ["Timetable"]
describe(Period, lambda t: t.name, ("name",))
describe(Timetable, lambda t: t.name, ("name",))


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewTimetable(Body):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    copy_from: uuid.UUID | None = None


class Slot(Body):
    section_id: uuid.UUID
    weekday: Annotated[int, Field(ge=0, le=6)]
    period_id: uuid.UUID
    subject_id: uuid.UUID
    employee_id: uuid.UUID | None = None
    room_id: uuid.UUID | None = None


class Fill(Body):
    weekdays: Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)] = [0, 1, 2, 3, 4, 5]


class Cover(Body):
    entry_id: uuid.UUID
    date: date
    substitute_id: uuid.UUID
    note: Annotated[str, Field(max_length=200)] = ""


@router.get("/timetables", tags=TAG, dependencies=[require("timetable.read")])
def timetables(db: Db, ctx: Member) -> list[dict[str, Any]]:
    query = select(Timetable).where(Timetable.academic_year_id == current_year(db).id).order_by(Timetable.created_at.desc())
    if not ctx.can("timetable.write"):
        query = query.where(Timetable.status == "published")
    return [row_dict(t) for t in db.scalars(query)]


@router.post("/timetables", tags=TAG, status_code=201, dependencies=[require("timetable.write")])
def create(body: NewTimetable, db: Db, ctx: Member) -> dict[str, Any]:
    if body.copy_from:
        return row_dict(service.copy(db, ctx, body.copy_from, body.name))
    timetable = Timetable(academic_year_id=current_year(db).id, name=body.name)
    db.add(timetable)
    db.flush()
    audit(db, ctx, "timetable.create", "timetables", timetable.id, summary=f"Created {timetable.name}")
    return row_dict(timetable)


@router.delete("/timetables/{timetable_id}", tags=TAG, status_code=204, dependencies=[require("timetable.write")])
def delete(timetable_id: uuid.UUID, db: Db, ctx: Member) -> None:
    timetable = service.need_draft(db, timetable_id)
    audit(db, ctx, "timetable.delete", "timetables", timetable.id, summary=f"Deleted {timetable.name}")
    db.delete(timetable)


def _readable(db: Session, ctx: Ctx, timetable_id: uuid.UUID) -> Timetable:
    timetable = db.get(Timetable, timetable_id)
    if timetable is None or (timetable.status != "published" and not ctx.can("timetable.write")):
        raise not_found("Timetable")
    return timetable


@router.get("/timetables/{timetable_id}/grid", tags=TAG, dependencies=[require("timetable.read")])
def grid(timetable_id: uuid.UUID, db: Db, ctx: Member, section_id: uuid.UUID | None = None, employee_id: uuid.UUID | None = None) -> dict[str, Any]:
    timetable = _readable(db, ctx, timetable_id)
    where = {k: v for k, v in (("section_id", section_id), ("employee_id", employee_id)) if v}
    if not where:
        raise invalid("Choose a section or a teacher.", section_id="This is required.")
    return {"timetable": row_dict(timetable), "periods": [row_dict(p) for p in db.scalars(select(Period).order_by(Period.position))],
            "entries": service.entries(db, timetable_id, **where)}


@router.get("/timetables/{timetable_id}/issues", tags=TAG, dependencies=[require("timetable.write")])
def issues(timetable_id: uuid.UUID, db: Db) -> list[dict[str, str]]:
    return service.issues(db, timetable_id)


@router.put("/timetables/{timetable_id}/slot", tags=TAG, dependencies=[require("timetable.write")])
def set_slot(timetable_id: uuid.UUID, body: Slot, db: Db, ctx: Member) -> dict[str, Any]:
    """Put a lesson in a slot, replacing what the section has there."""
    service.need_draft(db, timetable_id)
    values = body.model_dump()
    existing = db.scalars(select(TimetableEntry).where(TimetableEntry.timetable_id == timetable_id, TimetableEntry.section_id == body.section_id,
                                                       TimetableEntry.weekday == body.weekday, TimetableEntry.period_id == body.period_id)).first()
    service.check_slot(db, timetable_id, values, ignore=existing.id if existing else None)
    entry = existing or TimetableEntry(timetable_id=timetable_id)
    for name, value in values.items():
        setattr(entry, name, value)
    db.add(entry)
    db.flush()
    return next(e for e in service.entries(db, timetable_id, section_id=body.section_id) if e["id"] == entry.id)


@router.delete("/timetables/{timetable_id}/slot/{entry_id}", tags=TAG, status_code=204, dependencies=[require("timetable.write")])
def clear_slot(timetable_id: uuid.UUID, entry_id: uuid.UUID, db: Db) -> None:
    service.need_draft(db, timetable_id)
    entry = db.get(TimetableEntry, entry_id)
    if entry is None or entry.timetable_id != timetable_id:
        raise not_found("Lesson")
    db.delete(entry)


@router.post("/timetables/{timetable_id}/fill", tags=TAG, dependencies=[require("timetable.write")])
def fill(timetable_id: uuid.UUID, body: Fill, db: Db, ctx: Member) -> dict[str, Any]:
    return service.fill(db, ctx, timetable_id, sorted(set(body.weekdays)))


@router.post("/timetables/{timetable_id}/publish", tags=TAG, dependencies=[require("timetable.publish")])
def publish(timetable_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.publish(db, ctx, timetable_id))


@router.get("/timetables/{timetable_id}/pdf", tags=TAG, dependencies=[require("timetable.read")])
def pdf(timetable_id: uuid.UUID, db: Db, ctx: Member, section_id: uuid.UUID | None = None, employee_id: uuid.UUID | None = None) -> Response:
    data = grid(timetable_id, db, ctx, section_id, employee_id)
    owner = section_names(db, [section_id]).get(section_id) if section_id else db.scalar(select(Employee.full_name).where(Employee.id == employee_id))
    if owner is None:
        raise not_found("Timetable")
    cells = {(e["weekday"], e["period_id"]): e for e in data["entries"]}
    days = [d for d in range(7) if d < 6 or any(k[0] == d for k in cells)]
    content = render_pdf("timetable.html", school=db.get_one(Tenant, ctx.tenant), owner=owner, name=data["timetable"]["name"], days=[(d, service.DAYS[d]) for d in days],
                         periods=data["periods"], cells={f"{d}:{p}": e for (d, p), e in cells.items()}, by_teacher=section_id is None)
    return pdf_response(f"Timetable {owner}", content)


@router.get("/timetable/day", tags=TAG, dependencies=[require("timetable.read")])
def my_day(db: Db, ctx: Member, on: date | None = None, section_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """A teacher's lessons for a day, or a section's."""
    if section_id:
        allowed = visible_sections(db, ctx)
        if allowed is not None and section_id not in allowed:
            raise forbidden("You are not assigned to this section.")
        if db.get(Section, section_id) is None:
            raise not_found("Section")
        return service.day_lessons(db, on or date.today(), section_id=section_id)
    return service.day_lessons(db, on or date.today(), employee_id=ctx.employee_id) if ctx.employee_id else []


@router.get("/timetable/cover", tags=TAG, dependencies=[require("timetable.write")])
def cover(db: Db, on: date | None = None) -> list[dict[str, Any]]:
    return service.cover_needed(db, on or date.today())


@router.post("/timetable/cover", tags=TAG, status_code=201, dependencies=[require("timetable.write")])
def assign_cover(body: Cover, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.assign_cover(db, ctx, body.entry_id, body.date, body.substitute_id, body.note))


def _period_rules(db: Session, ctx: Ctx, obj: Period, values: dict[str, Any]) -> None:
    if obj.ends_at <= obj.starts_at:
        raise invalid("The period must end after it starts.", ends_at="Must be later.")
    for other in db.scalars(select(Period).where(Period.id != obj.id)):
        if obj.starts_at < other.ends_at and other.starts_at < obj.ends_at:
            raise conflict(f"This overlaps with {other.name}.")


register(router, Resource("periods", Period, "Period", "/periods", "timetable.read", "timetable.write", order="position", before_save=_period_rules,
                          columns=("position", "name", "starts_at", "ends_at", "is_break")))
