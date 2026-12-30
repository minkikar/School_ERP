import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics.service import need_student, visible_sections, visible_student_filter
from app.modules.communication.service import notify_families
from app.modules.people.models import Student
from app.modules.welfare.models import CounsellingSession, DisciplinaryAction, Incident

router = APIRouter()
describe(Incident, lambda t: t.category + ", " + t.severity, ("description",), "discipline.read")


@router.post("/incidents/{incident_id}/inform-parent", tags=["Discipline"], dependencies=[require("discipline.write")])
def inform_parent(incident_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    """Tells the family that the school wants to talk. The details stay out of email and SMS."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise not_found("Incident")
    student = need_student(db, ctx, incident.student_id)
    if incident.parent_informed_at:
        raise conflict("The family has already been informed.")
    incident.parent_informed_at = datetime.now(UTC)
    good = incident.category == "positive"
    notify_families(db, [student.id], "general", "A good word about {student}" if good else "The school would like to talk to you about {student}",
                    "Sign in to Satrika for details." if good else "Please contact the class teacher, or sign in to Satrika for details.", "/family/conduct")
    audit(db, ctx, "discipline.inform", "incidents", incident.id, summary=f"Informed {student.full_name}'s family")
    db.flush()
    return row_dict(incident)


def _scoped(model: Any) -> Any:
    def scope(db: Session, ctx: Ctx, query: Any) -> Any:
        if visible_sections(db, ctx) is None:
            return query
        return query.where(model.student_id.in_(select(Student.id).where(visible_student_filter(db, ctx))))
    return scope


def _incident_rules(db: Session, ctx: Ctx, obj: Incident, values: dict[str, Any]) -> None:
    need_student(db, ctx, obj.student_id)
    obj.reported_by = obj.reported_by or ctx.user_id
    if obj.happened_on > date.today():
        raise invalid("The date can't be in the future.", happened_on="In the future.")


def _action_scope(db: Session, ctx: Ctx, query: Any) -> Any:
    if visible_sections(db, ctx) is None:
        return query
    return query.where(DisciplinaryAction.incident_id.in_(select(Incident.id).join(Student, Student.id == Incident.student_id).where(visible_student_filter(db, ctx))))


def _action_rules(db: Session, ctx: Ctx, obj: DisciplinaryAction, values: dict[str, Any]) -> None:
    if ctx.scope == "assigned" and obj.kind == "suspension":
        raise forbidden("Only the principal's office can record a suspension.")
    if obj.to_date and obj.to_date < obj.from_date:
        raise invalid("The last day is before the first day.", to_date="Must not be earlier.")
    obj.decided_by = obj.decided_by or ctx.user_id


def _session_rules(db: Session, ctx: Ctx, obj: CounsellingSession, values: dict[str, Any]) -> None:
    obj.counsellor_id = obj.counsellor_id or ctx.employee_id


register(router, Resource("incidents", Incident, "Incident", "/incidents", "discipline.read", "discipline.write", search=("description",), order="-happened_on", filters=("category", "severity", "status"), scope=_scoped(Incident),
                          before_save=_incident_rules, actions=frozenset({"create", "update"}), columns=("happened_on", "student_id", "category", "severity", "status", "parent_informed_at")))
register(router, Resource("disciplinary_actions", DisciplinaryAction, "Action", "/disciplinary-actions", "discipline.read", "discipline.write", order="-from_date", filters=("kind",), scope=_action_scope, before_save=_action_rules,
                          actions=frozenset({"create", "update"}), columns=("incident_id", "kind", "from_date", "to_date", "details")))
register(router, Resource("counselling_sessions", CounsellingSession, "Counselling session", "/counselling", "counselling.read", "counselling.write", search=("reason",), order="-scheduled_at", filters=("status",), before_save=_session_rules,
                          actions=frozenset({"create", "update"}), columns=("scheduled_at", "student_id", "counsellor_id", "reason", "status", "follow_up_on"), help="Only counsellors can open these records. Families never see the notes."))
