import uuid
from datetime import UTC, date, datetime, time
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, register, row_dict, with_labels
from app.core.db import Session
from app.core.errors import conflict, not_found
from app.core.sequence import next_number
from app.modules.communication.service import notify, notify_families
from app.modules.front_office.models import Appointment, CallLog, GatePass, Parcel, Visitor
from app.modules.people.models import Employee, Guardian, Student, StudentGuardian

router = APIRouter()
TAG = ["Front office"]
R, W = "front_office.read", "front_office.write"


@router.get("/front-office/today", tags=TAG, dependencies=[require(R)])
def today(db: Db) -> dict[str, Any]:
    start = datetime.combine(date.today(), time.min, UTC)
    inside = [row_dict(v) for v in db.scalars(select(Visitor).where(Visitor.left_at.is_(None)).order_by(Visitor.arrived_at.desc()).limit(100))]
    appointments = with_labels(db, Appointment, [row_dict(a) for a in db.scalars(select(Appointment).where(func.date(Appointment.starts_at) == date.today()).order_by(Appointment.starts_at))])
    passes = with_labels(db, GatePass, [row_dict(g) for g in db.scalars(select(GatePass).where(GatePass.status == "issued").order_by(GatePass.created_at.desc()).limit(50))])
    return {"inside": inside, "appointments": appointments, "gate_passes": passes, "visitors_today": db.scalar(select(func.count(Visitor.id)).where(Visitor.arrived_at >= start)),
            "parcels_waiting": db.scalar(select(func.count(Parcel.id)).where(Parcel.direction == "received", Parcel.collected_at.is_(None))),
            "calls_to_return": db.scalar(select(func.count(CallLog.id)).where(CallLog.is_closed.is_(False), CallLog.follow_up_at.is_not(None)))}


@router.post("/front-office/visitors/{visitor_id}/leave", tags=TAG, dependencies=[require(W)])
def visitor_leaves(visitor_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.get(Visitor, visitor_id)
    if row is None or row.left_at:
        raise conflict("This visitor has already left.")
    row.left_at = datetime.now(UTC)
    audit(db, ctx, "front_office.visitor_out", "visitors", row.id, summary=f"{row.full_name} left")
    db.flush()
    return row_dict(row)


@router.get("/front-office/pickup/{student_id}", tags=TAG, dependencies=[require(W)])
def who_can_collect(student_id: uuid.UUID, db: Db) -> list[dict[str, Any]]:
    """Guardians the family has approved to collect this child."""
    return [{"name": n, "relation": r, "phone": p, "allowed": ok} for n, r, p, ok in db.execute(select(Guardian.full_name, StudentGuardian.relation, Guardian.phone, StudentGuardian.can_pick_up)
            .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id).where(StudentGuardian.student_id == student_id))]


@router.post("/front-office/gate-passes/{pass_id}/use", tags=TAG, dependencies=[require(W)])
def use_pass(pass_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.scalars(select(GatePass).where(GatePass.id == pass_id).with_for_update()).first()
    if row is None:
        raise not_found("Gate pass")
    if row.status != "issued":
        raise conflict(f"This gate pass is already {row.status}.")
    row.status, row.left_at = "used", datetime.now(UTC)
    notify_families(db, [row.student_id], "general", "{student} has left school", f"Collected by {row.collected_by}. Gate pass {row.number}.", "/family")
    audit(db, ctx, "front_office.gate_pass", "gate_passes", row.id, summary=f"Gate pass {row.number} used, collected by {row.collected_by}")
    db.flush()
    return row_dict(row)


def _pass_rules(db: Session, ctx: Ctx, obj: GatePass, values: dict[str, Any]) -> None:
    """Someone who isn't an approved guardian may collect a child only if the reason says who allowed it."""
    if not obj.number:
        obj.number, obj.issued_by = next_number(db, "gate_pass"), ctx.user_id
    approved = {n.lower() for n in db.scalars(select(Guardian.full_name).join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id).where(StudentGuardian.student_id == obj.student_id, StudentGuardian.can_pick_up))}
    if obj.collected_by.lower() not in approved and "authorised by" not in obj.reason.lower():
        raise conflict("This person is not on the approved list. If a guardian allowed it, write “Authorised by” and their name in the reason.", "not_approved")


def _pass_notice(db: Session, ctx: Ctx, obj: GatePass, values: dict[str, Any]) -> None:
    if db.scalar(select(func.count()).where(Student.id == obj.student_id)) and "student_id" in values:
        notify_families(db, [obj.student_id], "general", "Gate pass issued for {student}", f"To be collected by {obj.collected_by}. Reason: {obj.reason}", "/family")


def _appointment_notice(db: Session, ctx: Ctx, obj: Appointment, values: dict[str, Any]) -> None:
    if obj.employee_id and ("starts_at" in values or "employee_id" in values):
        notify(db, [db.get_one(Employee, obj.employee_id).user_id], "meeting", f"Appointment with {obj.visitor_name}", f"{obj.purpose}", "/app")


register(router, Resource("visitors", Visitor, "Visitor", "/front-office/visitors", R, W, search=("full_name", "phone", "badge_no"), order="-arrived_at", filters=("purpose",), columns=("full_name", "phone", "purpose", "meeting", "arrived_at", "left_at")))
register(router, Resource("gate_passes", GatePass, "Gate pass", "/front-office/gate-passes", R, W, plural="Gate passes", search=("number", "collected_by"), filters=("status",), readonly=("status", "issued_by", "left_at"), before_save=_pass_rules,
                          after_save=_pass_notice, actions=frozenset({"create"}), columns=("number", "student_id", "collected_by", "reason", "status", "left_at")))
register(router, Resource("call_logs", CallLog, "Call", "/front-office/calls", R, W, search=("caller", "phone", "subject"), order="-called_at", filters=("direction", "is_closed"), columns=("called_at", "caller", "phone", "subject", "follow_up_at", "is_closed")))
register(router, Resource("parcels", Parcel, "Parcel", "/front-office/parcels", R, W, search=("party", "tracking_no", "recipient"), order="-handled_at", filters=("direction",), columns=("handled_at", "direction", "party", "recipient", "courier", "collected_at")))
register(router, Resource("appointments", Appointment, "Appointment", "/front-office/appointments", R, W, search=("visitor_name", "phone"), order="-starts_at", filters=("status",), after_save=_appointment_notice,
                          columns=("starts_at", "visitor_name", "phone", "employee_id", "purpose", "status")))
