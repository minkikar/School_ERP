import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, invalid, not_found
from app.modules.communication.service import notify_families
from app.modules.fees import service as fees
from app.modules.hostel.models import (
    Hostel,
    HostelAllocation,
    HostelAttendance,
    HostelBed,
    HostelLeave,
    HostelRoom,
    HostelVisitor,
    MessMenu,
)
from app.modules.people.models import Student

router = APIRouter()
TAG = ["Hostel"]
describe(Hostel, lambda t: t.name, ("name",), "hostel.read")
describe(HostelRoom, lambda t: select(Hostel.name + ", " + t.name).where(Hostel.id == t.hostel_id).scalar_subquery(), ("name",), "hostel.read")
describe(HostelBed, lambda t: t.name, ("name",), "hostel.read")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Allocate(Body):
    student_id: uuid.UUID
    bed_id: uuid.UUID
    started_on: date | None = None


class NightMark(Body):
    student_id: uuid.UUID
    status: Literal["present", "absent", "on_leave"]


class Night(Body):
    hostel_id: uuid.UUID
    date: date
    rows: Annotated[list[NightMark], Field(min_length=1, max_length=1000)]


class LeaveMove(Body):
    status: Literal["approved", "rejected", "out", "returned"]


class Bill(Body):
    month: date
    due_on: date


class Rooms(Body):
    hostel_id: uuid.UUID
    names: Annotated[list[Annotated[str, Field(min_length=1, max_length=30)]], Field(min_length=1, max_length=100)]
    floor: Annotated[int, Field(ge=-2, le=50)] = 0
    beds: Annotated[int, Field(ge=1, le=20)]


def _residents(db: Session, hostel_id: uuid.UUID | None = None) -> list[Any]:
    query = (select(HostelAllocation, Student.full_name, HostelBed.name.label("bed"), HostelRoom.name.label("room"), Hostel.id.label("hostel_id"), Hostel.name.label("hostel"), Hostel.monthly_fee_paise)
             .join(Student, Student.id == HostelAllocation.student_id).join(HostelBed, HostelBed.id == HostelAllocation.bed_id).join(HostelRoom, HostelRoom.id == HostelBed.room_id).join(Hostel, Hostel.id == HostelRoom.hostel_id)
             .where(HostelAllocation.ended_on.is_(None)).order_by(Hostel.name, HostelRoom.name, HostelBed.name))
    return list(db.execute(query.where(Hostel.id == hostel_id) if hostel_id else query))


@router.get("/hostel/overview", tags=TAG, dependencies=[require("hostel.read")])
def overview(db: Db) -> list[dict[str, Any]]:
    """Every hostel with its rooms and beds, and who sleeps where."""
    people = {r.HostelAllocation.bed_id: r for r in _residents(db)}
    beds: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for bed in db.scalars(select(HostelBed).order_by(HostelBed.name)):
        person = people.get(bed.id)
        beds.setdefault(bed.room_id, []).append({"id": bed.id, "name": bed.name, "is_usable": bed.is_usable, "student_id": person.HostelAllocation.student_id if person else None, "student": person.full_name if person else None,
                                                 "allocation_id": person.HostelAllocation.id if person else None})
    rooms: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for room in db.scalars(select(HostelRoom).order_by(HostelRoom.floor, HostelRoom.name)):
        rooms.setdefault(room.hostel_id, []).append(row_dict(room) | {"beds": beds.get(room.id, [])})
    result = []
    for hostel in db.scalars(select(Hostel).order_by(Hostel.name)):
        own = [b for r in rooms.get(hostel.id, []) for b in r["beds"]]
        result.append(row_dict(hostel) | {"rooms": rooms.get(hostel.id, []), "beds": len(own), "occupied": sum(1 for b in own if b["student_id"])})
    return result


@router.post("/hostel/rooms/bulk", tags=TAG, status_code=201, dependencies=[require("hostel.write")])
def add_rooms(body: Rooms, db: Db, ctx: Member) -> dict[str, int]:
    if db.get(Hostel, body.hostel_id) is None:
        raise not_found("Hostel")
    for name in dict.fromkeys(body.names):
        room = HostelRoom(hostel_id=body.hostel_id, name=name, floor=body.floor)
        db.add(room)
        db.flush()
        db.add_all(HostelBed(room_id=room.id, name=f"Bed {n + 1}") for n in range(body.beds))
    db.flush()
    audit(db, ctx, "hostel.rooms", "hostels", body.hostel_id, summary=f"Added {len(set(body.names))} rooms")
    return {"rooms": len(set(body.names)), "beds": len(set(body.names)) * body.beds}


@router.post("/hostel/allocations", tags=TAG, status_code=201, dependencies=[require("hostel.write")])
def allocate(body: Allocate, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.execute(select(HostelBed, Hostel).join(HostelRoom, HostelRoom.id == HostelBed.room_id).join(Hostel, Hostel.id == HostelRoom.hostel_id).where(HostelBed.id == body.bed_id).with_for_update(of=HostelBed)).first()
    student = db.get(Student, body.student_id)
    if row is None or not row[0].is_usable:
        raise invalid("Choose a usable bed.", bed_id="Not available.")
    if student is None or student.status != "active":
        raise not_found("Student")
    if (row[1].kind, student.gender) in (("girls", "male"), ("boys", "female")):
        raise conflict(f"{row[1].name} is a {row[1].kind}' hostel.")
    if db.scalar(select(HostelAllocation.id).where(HostelAllocation.bed_id == body.bed_id, HostelAllocation.ended_on.is_(None))):
        raise conflict("Someone already has this bed.")
    for old in db.scalars(select(HostelAllocation).where(HostelAllocation.student_id == body.student_id, HostelAllocation.ended_on.is_(None))):
        old.ended_on = date.today()
    db.flush()
    allocation = HostelAllocation(student_id=body.student_id, bed_id=body.bed_id, started_on=body.started_on or date.today())
    db.add(allocation)
    db.flush()
    audit(db, ctx, "hostel.allocate", "hostel_allocations", allocation.id, summary=f"{student.full_name} moved into {row[1].name}")
    return row_dict(allocation)


@router.post("/hostel/allocations/{allocation_id}/end", tags=TAG, status_code=204, dependencies=[require("hostel.write")])
def vacate(allocation_id: uuid.UUID, db: Db, ctx: Member) -> None:
    row = db.get(HostelAllocation, allocation_id)
    if row is None or row.ended_on:
        raise not_found("Allocation")
    row.ended_on = date.today()
    audit(db, ctx, "hostel.vacate", "hostel_allocations", row.id, summary="Vacated a hostel bed")


@router.get("/hostel/night", tags=TAG, dependencies=[require("hostel.read")])
def night(hostel_id: uuid.UUID, db: Db, on: date | None = None) -> dict[str, Any]:
    day = on or date.today()
    marks = dict(db.execute(select(HostelAttendance.student_id, HostelAttendance.status).where(HostelAttendance.hostel_id == hostel_id, HostelAttendance.date == day)).tuples().all())
    away = set(db.scalars(select(HostelLeave.student_id).where(HostelLeave.status.in_(("approved", "out")), func.date(HostelLeave.leaves_at) <= day, func.date(HostelLeave.returns_at) > day)))
    return {"date": day, "marked": bool(marks), "students": [{"id": r.HostelAllocation.student_id, "name": r.full_name, "room": r.room, "bed": r.bed,
            "status": marks.get(r.HostelAllocation.student_id, "on_leave" if r.HostelAllocation.student_id in away else "present")} for r in _residents(db, hostel_id)]}


@router.post("/hostel/night", tags=TAG, dependencies=[require("hostel.write")])
def mark_night(body: Night, db: Db, ctx: Member) -> dict[str, int]:
    if body.date > date.today():
        raise invalid("Attendance can't be marked for a future date.", date="In the future.")
    residents = {r.HostelAllocation.student_id for r in _residents(db, body.hostel_id)}
    existing = {a.student_id: a for a in db.scalars(select(HostelAttendance).where(HostelAttendance.date == body.date, HostelAttendance.hostel_id == body.hostel_id))}
    missing = []
    for row in body.rows:
        if row.student_id not in residents:
            raise invalid("A student no longer lives in this hostel.", rows="Reload the page.")
        record = existing.get(row.student_id) or HostelAttendance(student_id=row.student_id, hostel_id=body.hostel_id, date=body.date)
        if row.status == "absent" and (row.student_id not in existing or record.status != "absent"):
            missing.append(row.student_id)
        record.status, record.marked_by = row.status, ctx.user_id
        db.add(record)
    db.flush()
    if missing and body.date == date.today():
        notify_families(db, missing, "absence", "{student} was not in the hostel at roll call", f"{body.date:%d %B %Y}. Please contact the warden.", "/family")
    audit(db, ctx, "hostel.attendance", "hostels", body.hostel_id, summary=f"Night roll call for {body.date:%d %b}: {len(missing)} absent")
    return {"marked": len(body.rows), "alerts": len(missing)}


NEXT = {"pending": {"approved", "rejected"}, "approved": {"out", "rejected"}, "out": {"returned"}}


@router.post("/hostel/leaves/{leave_id}/move", tags=TAG, dependencies=[require("hostel.write")])
def move_leave(leave_id: uuid.UUID, body: LeaveMove, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.scalars(select(HostelLeave).where(HostelLeave.id == leave_id).with_for_update()).first()
    if row is None or body.status not in NEXT.get(row.status, set()):
        raise conflict("That step isn't possible for this leave.")
    row.status = body.status
    if body.status in ("approved", "rejected"):
        row.decided_by = ctx.user_id
    text = {"approved": "Hostel leave approved for {student}", "rejected": "Hostel leave not approved for {student}", "out": "{student} has left the hostel", "returned": "{student} is back in the hostel"}[body.status]
    notify_families(db, [row.student_id], "leave_decision", text, f"{datetime.now(UTC):%d %b}. {row.destination}", "/family")
    audit(db, ctx, "hostel.leave", "hostel_leaves", row.id, summary=f"Hostel leave {body.status}")
    db.flush()
    return row_dict(row)


@router.post("/hostel/bill", tags=TAG, dependencies=[require("fees.configure", "hostel.write")])
def bill(body: Bill, db: Db, ctx: Member) -> dict[str, int]:
    head, title, issued = fees.head_for(db, "hostel", "Hostel"), f"Hostel, {body.month:%B %Y}", 0
    end = (body.month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for row in _residents(db):
        if row.monthly_fee_paise and row.HostelAllocation.started_on < end and fees.charge(db, ctx, row.HostelAllocation.student_id, head, title, row.monthly_fee_paise, body.due_on):
            issued += 1
    audit(db, ctx, "hostel.bill", "fee_invoices", summary=f"Issued {issued} invoices for {title}")
    return {"issued": issued}


def _leave_rules(db: Session, ctx: Ctx, obj: HostelLeave, values: dict[str, Any]) -> None:
    if obj.returns_at <= obj.leaves_at:
        raise invalid("The return must be after the departure.", returns_at="Must be later.")
    if db.scalar(select(HostelAllocation.id).where(HostelAllocation.student_id == obj.student_id, HostelAllocation.ended_on.is_(None))) is None:
        raise invalid("This student doesn't live in a hostel.", student_id="Not a resident.")


R, W = "hostel.read", "hostel.write"
register(router, Resource("hostels", Hostel, "Hostel", "/hostel/hostels", R, W, order="name", columns=("name", "kind", "warden_id", "monthly_fee_paise")))
register(router, Resource("hostel_rooms", HostelRoom, "Room", "/hostel/rooms", R, W, search=("name",), order="name", columns=("hostel_id", "name", "floor")))
register(router, Resource("hostel_leaves", HostelLeave, "Hostel leave", "/hostel/leaves", R, W, plural="Hostel leave", order="-leaves_at", filters=("status",), readonly=("status", "decided_by"), before_save=_leave_rules,
                          actions=frozenset({"create", "update"}), columns=("student_id", "leaves_at", "returns_at", "destination", "escort", "status")))
register(router, Resource("hostel_visitors", HostelVisitor, "Hostel visitor", "/hostel/visitors", R, W, search=("visitor_name", "phone"), order="-arrived_at", columns=("student_id", "visitor_name", "relation", "arrived_at", "left_at")))
register(router, Resource("mess_menus", MessMenu, "Mess menu", "/hostel/mess", R, W, order="weekday", columns=("hostel_id", "weekday", "meal", "items")))
