import secrets
import uuid
from datetime import date
from typing import Any

import segno
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import settings
from app.core.context import Ctx
from app.core.errors import conflict, invalid, not_found
from app.core.export import render_pdf, rupees
from app.core.sequence import next_number
from app.modules.academics.models import AcademicYear, SchoolClass, Section
from app.modules.academics.service import section_names
from app.modules.documents.models import Certificate
from app.modules.people import service as people
from app.modules.people.models import Employee, Enrolment, Guardian, Student, StudentGuardian
from app.modules.tenancy.models import Tenant

KINDS = {"transfer": "Transfer certificate", "bonafide": "Bonafide certificate", "character": "Character certificate", "participation": "Certificate of participation",
         "course_completion": "Certificate of completion", "experience": "Experience certificate"}


def _student_data(db: Session, student: Student) -> dict[str, Any]:
    enrolments = db.execute(select(Enrolment, SchoolClass.name, AcademicYear.name).join(Section, Section.id == Enrolment.section_id).join(SchoolClass, SchoolClass.id == Section.class_id).join(AcademicYear, AcademicYear.id == Enrolment.academic_year_id)
                            .where(Enrolment.student_id == student.id).order_by(Enrolment.started_on)).all()
    guardians = {relation: name for relation, name in db.execute(select(StudentGuardian.relation, Guardian.full_name).join(Guardian, Guardian.id == StudentGuardian.guardian_id).where(StudentGuardian.student_id == student.id))}
    last = enrolments[-1] if enrolments else None
    return {"name": student.full_name, "admission_no": student.admission_no, "gender": student.gender, "date_of_birth": student.date_of_birth.isoformat(), "admitted_on": student.admitted_on.isoformat(), "nationality": student.nationality,
            "mother": guardians.get("mother", ""), "father": guardians.get("father", ""), "guardian": next(iter(guardians.values()), ""), "section": section_names(db, [last[0].section_id]).get(last[0].section_id, "") if last else "", "class": last[1] if last else "",
            "year": last[2] if last else "", "first_class": enrolments[0][1] if enrolments else "", "pen": student.pen or "", "left_on": student.left_on.isoformat() if student.left_on else ""}


def issue(db: Session, ctx: Ctx, kind: str, student_id: uuid.UUID | None, employee_id: uuid.UUID | None, details: dict[str, str]) -> Certificate:
    if kind == "experience":
        employee = db.get(Employee, employee_id) if employee_id else None
        if employee is None:
            raise invalid("Choose a staff member.", employee_id="This is required.")
        data = {"name": employee.full_name, "employee_no": employee.employee_no, "joined_on": employee.joined_on.isoformat(), "left_on": employee.left_on.isoformat() if employee.left_on else "", "gender": employee.gender}
        who = employee.full_name
    else:
        student = db.scalars(select(Student).where(Student.id == student_id, Student.deleted_at.is_(None)).with_for_update()).first() if student_id else None
        if student is None:
            raise invalid("Choose a student.", student_id="This is required.")
        if kind == "transfer":
            _leave_with_certificate(db, ctx, student, details)
        data, who = _student_data(db, student), student.full_name
    certificate = Certificate(kind=kind, number=next_number(db, "transfer" if kind == "transfer" else "certificate"), student_id=student_id if kind != "experience" else None, employee_id=employee_id if kind == "experience" else None,
                              issued_on=date.today(), data=data | {k: v for k, v in details.items() if v}, verify_code=secrets.token_hex(8), issued_by=ctx.user_id)
    db.add(certificate)
    db.flush()
    audit(db, ctx, "documents.issue", "certificates", certificate.id, summary=f"Issued {KINDS[kind].lower()} {certificate.number} for {who}")
    return certificate


def _leave_with_certificate(db: Session, ctx: Ctx, student: Student, details: dict[str, str]) -> None:
    """A transfer certificate ends the student's time at the school, so dues must be settled first."""
    from app.modules.fees.service import balance
    from app.modules.library.models import Loan

    ctx.need("students.promote")
    if db.scalar(select(Certificate.id).where(Certificate.student_id == student.id, Certificate.kind == "transfer", Certificate.status == "issued")):
        raise conflict("A transfer certificate has already been issued. Revoke it before issuing another.")
    owed = balance(db, student.id)
    if owed > 0:
        raise conflict(f"{rupees(owed)} in fees is still due. Clear or cancel it first.", "dues_pending")
    if db.scalar(select(Loan.id).where(Loan.student_id == student.id, Loan.returned_on.is_(None)).limit(1)):
        raise conflict("The student still has library books.", "books_pending")
    if student.status == "active":
        people.leave_school(db, ctx, student, "transferred", date.today(), details.get("reason") or "Transfer certificate issued")
        db.flush()


def revoke(db: Session, ctx: Ctx, certificate_id: uuid.UUID, reason: str) -> Certificate:
    row = db.scalars(select(Certificate).where(Certificate.id == certificate_id).with_for_update()).first()
    if row is None or row.status == "revoked":
        raise not_found("Certificate")
    row.status, row.revoke_reason = "revoked", reason
    audit(db, ctx, "documents.revoke", "certificates", row.id, summary=f"Revoked {row.number}: {reason}")
    db.flush()
    return row


def qr(code: str) -> str:
    return segno.make(f"{settings.public_url}/verify/{code}", error="m").svg_data_uri(scale=4, border=0)


def certificate_pdf(db: Session, tenant_id: uuid.UUID, row: Certificate) -> bytes:
    issued_year = db.scalars(select(AcademicYear).where(AcademicYear.starts_on <= row.issued_on, AcademicYear.ends_on >= row.issued_on)).first()
    return render_pdf("certificate.html", school=db.get_one(Tenant, tenant_id), cert=row, data=row.data, title=KINDS[row.kind], qr=qr(row.verify_code), year=issued_year.name if issued_year else row.data.get("year", ""))


def photo_uri(db: Session, file_id: uuid.UUID | None) -> str:
    import base64

    from app.core import storage
    from app.modules.tenancy.models import FileObject

    file = db.get(FileObject, file_id) if file_id else None
    return f"data:{file.mime};base64,{base64.b64encode(storage.read(file.key)).decode()}" if file else ""


def id_cards(db: Session, tenant_id: uuid.UUID, people_rows: list[dict[str, Any]], valid_until: date) -> bytes:
    return render_pdf("id_cards.html", school=db.get_one(Tenant, tenant_id), people=people_rows, valid_until=valid_until)


def card_rows(db: Session, section_id: uuid.UUID | None, student_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    from app.modules.academics.service import current_year

    names = section_names(db)
    query = select(Student, Enrolment).join(Enrolment, Enrolment.student_id == Student.id).where(Enrolment.academic_year_id == current_year(db).id, Enrolment.status == "enrolled", Student.deleted_at.is_(None))
    query = query.where(Enrolment.section_id == section_id) if section_id else query.where(Student.id.in_(student_ids))
    rows = db.execute(query.order_by(Enrolment.roll_no)).all()
    contacts: dict[uuid.UUID, Any] = {}
    for link, guardian in db.execute(select(StudentGuardian, Guardian).join(Guardian, Guardian.id == StudentGuardian.guardian_id).where(StudentGuardian.student_id.in_([s.id for s, _ in rows])).order_by(StudentGuardian.is_primary)):
        contacts[link.student_id] = guardian
    return [{"name": s.full_name, "number": s.admission_no, "role": names.get(e.section_id, ""), "detail": f"Roll {e.roll_no}" if e.roll_no else "", "born": s.date_of_birth, "blood": s.blood_group or "",
             "guardian": contacts[s.id].full_name if s.id in contacts else "", "phone": contacts[s.id].phone if s.id in contacts else "", "photo": photo_uri(db, s.photo_file_id), "qr": segno.make(s.admission_no, error="m").svg_data_uri(scale=3, border=0)} for s, e in rows]
