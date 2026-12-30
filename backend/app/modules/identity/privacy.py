"""The school's side of consent records and privacy requests."""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Db, Member, require
from app.core.crud import row_dict
from app.core.errors import conflict, invalid, not_found
from app.core.export import attachment, file_name
from app.modules.identity.models import ConsentRecord, DataRequest
from app.modules.people.models import Enrolment, Guardian, Student, StudentGuardian

router = APIRouter(prefix="/privacy", tags=["Privacy"])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Answer(Body):
    status: Literal["in_progress", "completed", "declined"]
    response: Annotated[str, Field(max_length=4000)] = ""


class Consent(Body):
    student_id: uuid.UUID
    guardian_id: uuid.UUID
    purpose: Literal["admission_and_education", "photographs", "transport_tracking", "apaar", "third_party_messages"]
    given: bool = True
    method: Literal["signed_form", "in_person"] = "signed_form"


class Erase(Body):
    reason: Annotated[str, Field(min_length=10, max_length=400)]


@router.get("/requests", dependencies=[require("privacy.read")])
def requests(db: Db) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return [row_dict(r) | {"student": name, "is_overdue": r.status in ("open", "in_progress") and r.due_on < now} for r, name in db.execute(
        select(DataRequest, Student.full_name).outerjoin(Student, Student.id == DataRequest.student_id).order_by(DataRequest.closed_at.desc().nulls_first(), DataRequest.due_on))]


@router.post("/requests/{request_id}/answer", dependencies=[require("privacy.write")])
def answer(request_id: uuid.UUID, body: Answer, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.communication.service import notify

    row = db.scalars(select(DataRequest).where(DataRequest.id == request_id).with_for_update()).first()
    if row is None:
        raise not_found("Request")
    if row.status in ("completed", "declined"):
        raise conflict("This request is already closed.")
    if body.status != "in_progress" and not body.response:
        raise invalid("Write a reply to the family.", response="This is required.")
    row.status, row.response = body.status, body.response or row.response
    row.closed_at = datetime.now(UTC) if body.status != "in_progress" else None
    notify(db, [row.requested_by], "general", f"Your privacy request is {body.status.replace('_', ' ')}", body.response[:900], "/family/privacy")
    audit(db, ctx, "privacy.answer", "data_requests", row.id, summary=f"Privacy request {body.status.replace('_', ' ')}")
    db.flush()
    return row_dict(row)


@router.get("/consents", dependencies=[require("privacy.read")])
def consent_summary(db: Db) -> dict[str, Any]:
    """The latest choice for each student and purpose, and who has no admission consent on file."""
    latest = select(ConsentRecord.student_id, ConsentRecord.purpose, ConsentRecord.given, func.row_number().over(partition_by=(ConsentRecord.student_id, ConsentRecord.purpose), order_by=ConsentRecord.recorded_on.desc()).label("n")).subquery()
    counts = [{"purpose": p, "given": g, "students": c} for p, g, c in db.execute(select(latest.c.purpose, latest.c.given, func.count()).where(latest.c.n == 1).group_by(latest.c.purpose, latest.c.given))]
    have = select(latest.c.student_id).where(latest.c.n == 1, latest.c.purpose == "admission_and_education", latest.c.given)
    missing = [{"id": i, "name": n, "admission_no": a} for i, n, a in db.execute(select(Student.id, Student.full_name, Student.admission_no).where(Student.status == "active", Student.deleted_at.is_(None), Student.id.not_in(have)).order_by(Student.full_name).limit(200))]
    return {"counts": counts, "missing": missing, "missing_total": db.scalar(select(func.count(Student.id)).where(Student.status == "active", Student.deleted_at.is_(None), Student.id.not_in(have)))}


@router.post("/consents", status_code=201, dependencies=[require("privacy.write")])
def record_consent(body: Consent, db: Db, ctx: Member) -> dict[str, Any]:
    if db.scalar(select(StudentGuardian.id).where(StudentGuardian.student_id == body.student_id, StudentGuardian.guardian_id == body.guardian_id)) is None:
        raise invalid("Only this student's guardian can give consent.", guardian_id="Not a guardian of this student.")
    now = datetime.now(UTC)
    row = ConsentRecord(**body.model_dump(), recorded_on=now, withdrawn_at=None if body.given else now)
    db.add(row)
    db.flush()
    audit(db, ctx, "privacy.consent", "students", body.student_id, summary=f"Recorded consent for {body.purpose.replace('_', ' ')}")
    return row_dict(row)


@router.get("/students/{student_id}/export", dependencies=[require("privacy.write")])
def export_student(student_id: uuid.UUID, db: Db, ctx: Member) -> JSONResponse:
    """A machine-readable copy of what the school holds, to answer an access request.

    Counselling notes are named but not included: a counsellor must review them first."""
    from fastapi.encoders import jsonable_encoder

    from app.modules.communication.models import Complaint
    from app.modules.fees.service import account
    from app.modules.portal.service import achievements_of, attendance_of, results_of
    from app.modules.tenancy.files import attachments
    from app.modules.welfare.models import CounsellingSession, Incident

    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Student")
    data = {
        "exported_on": date.today(), "student": row_dict(student, ("tenant_id", "user_id")),
        "guardians": [row_dict(g, ("tenant_id", "user_id")) | {"relation": r} for g, r in db.execute(select(Guardian, StudentGuardian.relation).join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id).where(StudentGuardian.student_id == student_id))],
        "enrolments": [row_dict(e) for e in db.scalars(select(Enrolment).where(Enrolment.student_id == student_id))], "attendance": attendance_of(db, student), "results": results_of(db, student), "fees": account(db, student_id),
        "achievements": achievements_of(db, student), "incidents": [row_dict(i) for i in db.scalars(select(Incident).where(Incident.student_id == student_id))], "documents": attachments(db, "students", [student_id]).get(student_id, []),
        "complaints": [row_dict(c) for c in db.scalars(select(Complaint).where(Complaint.student_id == student_id))], "consents": [row_dict(c) for c in db.scalars(select(ConsentRecord).where(ConsentRecord.student_id == student_id))],
        "held_back": {"counselling_sessions": db.scalar(select(func.count(CounsellingSession.id)).where(CounsellingSession.student_id == student_id))},
    }
    audit(db, ctx, "privacy.export", "students", student_id, summary=f"Exported all data held about {student.full_name}")
    return JSONResponse(jsonable_encoder(data), headers=attachment(file_name(f"student data {student.admission_no}", "json")))


@router.post("/students/{student_id}/erase", status_code=204, dependencies=[require("privacy.write")])
def erase_student(student_id: uuid.UUID, body: Erase, db: Db, ctx: Member) -> None:
    """Removes personal details of someone who has left. Marks and fee records stay, without contact details,
    because schools must be able to account for them."""
    student = db.scalars(select(Student).where(Student.id == student_id).with_for_update()).first()
    if student is None:
        raise not_found("Student")
    if student.status == "active":
        raise conflict("A current student's record can't be erased. Record the withdrawal first.")
    for name in ("email", "phone", "blood_group", "medical_notes", "disability", "social_category", "photo_file_id", "pen", "apaar_id"):
        setattr(student, name, None)
    student.address = student.city = student.state = student.pincode = student.previous_school = student.mother_tongue = ""
    others = select(StudentGuardian.guardian_id).where(StudentGuardian.student_id != student_id)
    for guardian in db.scalars(select(Guardian).join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id).where(StudentGuardian.student_id == student_id, Guardian.id.not_in(others))):
        guardian.phone, guardian.alternate_phone, guardian.email, guardian.address, guardian.occupation = "erased", None, None, "", ""
    db.flush()
    audit(db, ctx, "privacy.erase", "students", student_id, summary="Erased personal details", changes={"reason": [None, body.reason]})
