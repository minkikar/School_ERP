"""The family API. Every route takes a student id and checks it belongs to the signed-in family first."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member
from app.core.crud import row_dict
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.integrations import payments as gateway
from app.modules.academics.models import CalendarEvent, Subject
from app.modules.academics.service import current_year
from app.modules.attendance import service as attendance
from app.modules.attendance.models import StudentLeave
from app.modules.communication import complaints
from app.modules.communication.models import Complaint, MeetingDay, MeetingSlot
from app.modules.exams import service as exams
from app.modules.exams.models import Exam, ExamPaper, ReportCard
from app.modules.fees import service as fees
from app.modules.fees.models import PaymentOrder, Receipt
from app.modules.identity.models import ConsentRecord, DataRequest
from app.modules.people.models import Employee, Enrolment
from app.modules.portal import service
from app.modules.tenancy.files import attachments

router = APIRouter(prefix="/family", tags=["Family"])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LeaveBody(Body):
    from_date: date
    to_date: date
    reason: Annotated[str, Field(min_length=3, max_length=400)]


class PayBody(Body):
    invoice_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]


class Simulate(Body):
    succeed: bool = True


class RecheckBody(Body):
    paper_id: uuid.UUID
    reason: Annotated[str, Field(min_length=10, max_length=400)]


class ComplaintBody(Body):
    category: Literal["academic", "fees", "transport", "hostel", "safety", "facilities", "staff", "other"]
    subject: Annotated[str, Field(min_length=3, max_length=200)]
    body: Annotated[str, Field(min_length=5, max_length=10_000)]


class ConsentBody(Body):
    purpose: Literal["photographs", "transport_tracking", "apaar", "third_party_messages"]
    given: bool


class RequestBody(Body):
    kind: Literal["access", "correction", "erasure", "withdraw_consent"]
    details: Annotated[str, Field(min_length=5, max_length=4000)]


def _guardian(ctx: Ctx) -> uuid.UUID:
    if ctx.guardian_id is None:
        raise forbidden("Only a parent or guardian can do this.")
    return ctx.guardian_id


@router.get("/children")
def children(db: Db, ctx: Member) -> list[dict[str, Any]]:
    return service.children_of(db, ctx)


@router.get("/{student_id}/home")
def home(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    """The first screen: is my child at school, what is due, and what needs me."""
    from app.modules.attendance.models import AttendanceRecord
    from app.modules.lms.assignments import for_student
    from app.modules.timetable.service import day_lessons

    student = service.need_child(db, ctx, student_id)
    year = current_year(db)
    today = db.scalars(select(AttendanceRecord).where(AttendanceRecord.student_id == student.id, AttendanceRecord.is_daily, AttendanceRecord.date == date.today())).first()
    summary = attendance.summaries(db, [student.id], year.starts_on, date.today()).get(student.id)
    account = fees.account(db, student.id)
    work = for_student(db, student.id) if "lms" in ctx.features else []
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student.id, Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled")).first()
    results = service.results_of(db, student)["exams"][:1]
    next_due = next((i for i in account["invoices"] if i["balance_paise"] > 0), None)
    return {
        "student": {"id": student.id, "name": student.full_name, "photo_file_id": student.photo_file_id}, "today": today.status if today else None, "attendance": summary,
        "fees": {"due_paise": account["due_paise"], "overdue_paise": account["overdue_paise"], "next": {"title": next_due["title"], "due_on": next_due["due_on"], "amount_paise": next_due["balance_paise"]} if next_due else None},
        "homework": {"to_do": sum(a["state"] in ("to_do", "returned") for a in work), "missing": sum(a["state"] == "missing" for a in work)},
        "latest_result": {"exam": results[0]["exam"], "percent": results[0]["percent"], "grade": results[0]["grade"], "outcome": results[0]["outcome"]} if results else None,
        "lessons": day_lessons(db, date.today(), section_id=enrolment.section_id) if enrolment else [], "upcoming": service.upcoming(db, student),
    }


@router.get("/{student_id}/profile")
def profile(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.people.models import Guardian, StudentGuardian

    student = service.need_child(db, ctx, student_id)
    guardians = [{"name": g.full_name, "relation": r, "phone": g.phone, "email": g.email, "can_pick_up": p} for g, r, p in db.execute(select(Guardian, StudentGuardian.relation, StudentGuardian.can_pick_up)
                 .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id).where(StudentGuardian.student_id == student_id))]
    child = next(c for c in service.children_of(db, ctx) if c["id"] == student_id)
    return {"student": row_dict(student, ("tenant_id", "deleted_at", "user_id")) | {"section": child["section"], "roll_no": child["roll_no"]}, "guardians": guardians, "achievements": service.achievements_of(db, student),
            "documents": attachments(db, "students", [student_id]).get(student_id, []), "certificates": _certificates(db, student_id)}


def _certificates(db: Session, student_id: uuid.UUID) -> list[dict[str, Any]]:
    from app.modules.documents.models import Certificate
    from app.modules.documents.service import KINDS

    return [{"id": c.id, "title": KINDS[c.kind], "number": c.number, "issued_on": c.issued_on} for c in db.scalars(select(Certificate).where(Certificate.student_id == student_id, Certificate.status == "issued").order_by(Certificate.issued_on.desc()))]


@router.get("/{student_id}/certificates/{certificate_id}/pdf")
def certificate(student_id: uuid.UUID, certificate_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    from app.core.export import pdf_response
    from app.modules.documents.models import Certificate
    from app.modules.documents.service import KINDS, certificate_pdf

    service.need_child(db, ctx, student_id)
    row = db.get(Certificate, certificate_id)
    if row is None or row.student_id != student_id or row.status != "issued":
        raise not_found("Certificate")
    return pdf_response(f"{KINDS[row.kind]} {row.number}", certificate_pdf(db, ctx.tenant, row))


# Attendance and leave --------------------------------------------------------------------------------------

@router.get("/{student_id}/attendance")
def child_attendance(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return service.attendance_of(db, service.need_child(db, ctx, student_id))


@router.post("/{student_id}/leave", status_code=201)
def ask_leave(student_id: uuid.UUID, body: LeaveBody, db: Db, ctx: Member) -> dict[str, Any]:
    _guardian(ctx)
    student = service.need_child(db, ctx, student_id)
    leave = attendance.request_leave(db, ctx.user_id, student, body.from_date, body.to_date, body.reason)
    audit(db, ctx, "attendance.leave_request", "student_leaves", leave.id, summary=f"Asked for leave for {student.full_name}")
    return row_dict(leave)


@router.post("/{student_id}/leave/{leave_id}/cancel", status_code=204)
def cancel_leave(student_id: uuid.UUID, leave_id: uuid.UUID, db: Db, ctx: Member) -> None:
    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    leave = db.scalars(select(StudentLeave).where(StudentLeave.id == leave_id, StudentLeave.student_id == student_id).with_for_update()).first()
    if leave is None or leave.status != "pending":
        raise conflict("Only a waiting request can be cancelled.")
    leave.status = "cancelled"


# Timetable, exams and results ------------------------------------------------------------------------------

@router.get("/{student_id}/timetable")
def child_timetable(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.timetable.models import Period
    from app.modules.timetable.service import entries, published

    service.need_child(db, ctx, student_id)
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == current_year(db).id, Enrolment.status == "enrolled")).first()
    timetable = published(db)
    return {"periods": [row_dict(p) for p in db.scalars(select(Period).order_by(Period.position))], "entries": entries(db, timetable.id, section_id=enrolment.section_id) if timetable and enrolment else []}


@router.get("/{student_id}/exams")
def child_exams(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    service.need_child(db, ctx, student_id)
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == current_year(db).id)).first()
    if enrolment is None:
        return []
    grouped: dict[uuid.UUID, dict[str, Any]] = {}
    for paper, exam, subject in db.execute(select(ExamPaper, Exam, Subject.name).join(Exam, Exam.id == ExamPaper.exam_id).join(Subject, Subject.id == ExamPaper.subject_id).where(
            ExamPaper.class_id == enrolment.class_id, Exam.academic_year_id == enrolment.academic_year_id, Exam.status != "draft").order_by(Exam.starts_on, ExamPaper.date, ExamPaper.starts_at)):
        card = grouped.setdefault(exam.id, {"id": exam.id, "name": exam.name, "starts_on": exam.starts_on, "ends_on": exam.ends_on, "instructions": exam.instructions, "published": exam.status == "published", "papers": []})
        card["papers"].append({"subject": subject, "date": paper.date, "starts_at": paper.starts_at, "minutes": paper.minutes, "max_marks": float(paper.max_marks)})
    return list(grouped.values())


@router.get("/{student_id}/results")
def child_results(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return service.results_of(db, service.need_child(db, ctx, student_id))


@router.post("/{student_id}/recheck", status_code=201)
def ask_recheck(student_id: uuid.UUID, body: RecheckBody, db: Db, ctx: Member) -> dict[str, Any]:
    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    return row_dict(exams.request_revaluation(db, ctx.user_id, student_id, body.paper_id, body.reason))


@router.get("/{student_id}/report-cards/{card_id}/pdf")
def child_report_card(student_id: uuid.UUID, card_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    from app.core.export import pdf_response, render_pdf
    from app.modules.exams.router import card_html

    student = service.need_child(db, ctx, student_id)
    card = db.get(ReportCard, card_id)
    if card is None or card.student_id != student_id or not card.is_published:
        raise not_found("Report card")
    return pdf_response(f"Report card {student.full_name}", render_pdf("report_card.html", **card_html(db, ctx.tenant, card)))


@router.get("/{student_id}/assignments")
def child_assignments(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    from app.modules.lms.assignments import for_student

    service.need_child(db, ctx, student_id)
    if "lms" not in ctx.features:
        return []
    return [a | {"can_submit": False} for a in for_student(db, student_id)]


@router.get("/{student_id}/learning")
def child_learning(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    from app.modules.lms.courses import courses_of_student, progress_of
    from app.modules.lms.router import grades_for

    service.need_child(db, ctx, student_id)
    if "lms" not in ctx.features:
        return []
    return [grades_for(db, c, student_id) | {"progress": progress_of(db, c.id, [student_id])[student_id]} for c in courses_of_student(db, student_id)]


# Fees ------------------------------------------------------------------------------------------------------

@router.get("/{student_id}/fees")
def child_fees(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    service.need_child(db, ctx, student_id)
    from app.core.config import settings

    return fees.account(db, student_id) | {"can_pay": ctx.guardian_id is not None, "payments_are_simulated": settings.payment_provider == "local"}


@router.get("/{student_id}/receipts/{receipt_id}/pdf")
def child_receipt(student_id: uuid.UUID, receipt_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    from app.modules.fees.router import receipt_pdf

    service.need_child(db, ctx, student_id)
    receipt = db.get(Receipt, receipt_id)
    if receipt is None or receipt.student_id != student_id:
        raise not_found("Receipt")
    return receipt_pdf(db, ctx.tenant, receipt)


@router.post("/{student_id}/pay", status_code=201)
def pay(student_id: uuid.UUID, body: PayBody, db: Db, ctx: Member) -> dict[str, Any]:
    _guardian(ctx)
    order = fees.start_order(db, ctx.user_id, service.need_child(db, ctx, student_id), body.invoice_ids)
    audit(db, ctx, "fees.order", "payment_orders", order.id, summary="Started an online payment")
    return row_dict(order)


@router.post("/{student_id}/pay/{order_id}/simulate")
def simulate(student_id: uuid.UUID, order_id: uuid.UUID, body: Simulate, db: Db, ctx: Member) -> dict[str, Any]:
    """Local only: stands in for the gateway's page. It signs a callback and sends it down the same
    verified path a real gateway would use. The payment and receipt are marked as simulated."""
    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    order = db.get(PaymentOrder, order_id)
    provider = gateway.provider()
    if order is None or order.student_id != student_id or not order.is_simulated:
        raise not_found("Payment order")
    if order.status != "created":
        raise conflict(f"This payment is already {order.status}.")
    raw, headers = provider.simulate(order.provider_order_id, order.amount_paise, body.succeed)
    receipt = fees.receive_event(db, provider.read_webhook(raw, headers), provider.name)
    return {"status": order.status, "receipt": row_dict(receipt) if receipt else None}


# Everything else -------------------------------------------------------------------------------------------

@router.get("/{student_id}/transport")
def child_transport(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any] | None:
    student = service.need_child(db, ctx, student_id)
    return service.transport_of(db, student) if "transport" in ctx.features else None


@router.get("/{student_id}/library")
def child_library(student_id: uuid.UUID, db: Db, ctx: Member, q: str = "") -> dict[str, Any]:
    from app.modules.library.models import Loan, Reservation
    from app.modules.library.router import search_books
    from app.modules.library.service import loans

    service.need_child(db, ctx, student_id)
    if "library" not in ctx.features:
        raise not_found("Library")
    return {"loans": loans(db, Loan.student_id == student_id, limit=50), "books": search_books(db, q, None, 40) if q.strip() else [],
            "reservations": [row_dict(r) for r in db.scalars(select(Reservation).where(Reservation.student_id == student_id, Reservation.status.in_(("waiting", "ready"))))]}


@router.post("/{student_id}/library/{book_id}/reserve", status_code=201)
def child_reserve(student_id: uuid.UUID, book_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.library.service import reserve

    service.need_child(db, ctx, student_id)
    if "library" not in ctx.features:
        raise not_found("Library")
    return row_dict(reserve(db, ctx, book_id, student_id, None))


@router.get("/{student_id}/calendar")
def child_calendar(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    service.need_child(db, ctx, student_id)
    year = current_year(db)
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == year.id)).first()
    return [row_dict(e) for e in db.scalars(select(CalendarEvent).where(CalendarEvent.academic_year_id == year.id, CalendarEvent.staff_only.is_(False),
            (CalendarEvent.class_id.is_(None)) | (CalendarEvent.class_id == (enrolment.class_id if enrolment else None))).order_by(CalendarEvent.starts_on))]


@router.get("/{student_id}/conduct")
def conduct(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    """Incidents the school has told the family about, and counselling appointments it has shared. Never notes."""
    from app.modules.welfare.models import CounsellingSession, DisciplinaryAction, Incident

    service.need_child(db, ctx, student_id)
    incidents = list(db.scalars(select(Incident).where(Incident.student_id == student_id, Incident.parent_informed_at.is_not(None)).order_by(Incident.happened_on.desc())))
    actions: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for action in db.scalars(select(DisciplinaryAction).where(DisciplinaryAction.incident_id.in_([i.id for i in incidents]))):
        actions.setdefault(action.incident_id, []).append({"kind": action.kind, "from_date": action.from_date, "to_date": action.to_date, "details": action.details})
    shared = db.scalars(select(CounsellingSession).where(CounsellingSession.student_id == student_id, CounsellingSession.inform_parent, CounsellingSession.status == "scheduled"))
    return {"incidents": [{"id": i.id, "happened_on": i.happened_on, "category": i.category, "severity": i.severity, "description": i.description, "actions": actions.get(i.id, [])} for i in incidents],
            "appointments": [{"id": s.id, "scheduled_at": s.scheduled_at} for s in shared]}


@router.get("/{student_id}/events")
def child_events(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    from app.modules.events.models import EventRegistration, SchoolEvent

    service.need_child(db, ctx, student_id)
    mine = {r.event_id: r for r in db.scalars(select(EventRegistration).where(EventRegistration.student_id == student_id))}
    return [row_dict(e) | {"registration": mine[e.id].status if e.id in mine else None, "position": mine[e.id].position if e.id in mine else ""} for e in db.scalars(
        select(SchoolEvent).where(SchoolEvent.status.in_(("published", "completed"))).order_by(SchoolEvent.starts_at.desc()).limit(60))]


@router.post("/{student_id}/events/{event_id}/join", status_code=201)
def join_event(student_id: uuid.UUID, event_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, int]:
    from app.modules.events.models import SchoolEvent
    from app.modules.events.router import join

    service.need_child(db, ctx, student_id)
    event = db.get(SchoolEvent, event_id)
    if event and event.needs_consent and ctx.guardian_id is None:
        raise forbidden("A parent needs to register you, because this event needs consent.")
    return {"registered": join(db, event_id, [student_id], ctx.guardian_id)}


@router.get("/{student_id}/meetings")
def child_meetings(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    from app.modules.academics.models import TeachingAssignment

    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == current_year(db).id)).first()
    if enrolment is None:
        return []
    subjects: dict[uuid.UUID, list[str]] = {}
    for employee_id, subject in db.execute(select(TeachingAssignment.employee_id, Subject.name).join(Subject, Subject.id == TeachingAssignment.subject_id).where(TeachingAssignment.section_id == enrolment.section_id, TeachingAssignment.academic_year_id == enrolment.academic_year_id)):
        subjects.setdefault(employee_id, []).append(subject)
    result = []
    for meeting in db.scalars(select(MeetingDay).where(MeetingDay.held_on >= date.today() - timedelta(days=30), MeetingDay.class_ids.contains([str(enrolment.class_id)])).order_by(MeetingDay.held_on)):
        teachers: dict[uuid.UUID, dict[str, Any]] = {}
        for slot, name in db.execute(select(MeetingSlot, Employee.full_name).join(Employee, Employee.id == MeetingSlot.employee_id).where(MeetingSlot.meeting_id == meeting.id, MeetingSlot.employee_id.in_(subjects)).order_by(MeetingSlot.starts_at)):
            card = teachers.setdefault(slot.employee_id, {"employee_id": slot.employee_id, "teacher": name, "subjects": subjects[slot.employee_id], "booked": None, "free": []})
            if slot.student_id == student_id:
                card["booked"] = {"id": slot.id, "starts_at": slot.starts_at, "summary": slot.summary}
            elif slot.student_id is None:
                card["free"].append({"id": slot.id, "starts_at": slot.starts_at})
        result.append(row_dict(meeting) | {"teachers": list(teachers.values()), "can_book": meeting.is_open and meeting.held_on >= date.today()})
    return result


@router.post("/{student_id}/meetings/{slot_id}/book")
def book_slot(student_id: uuid.UUID, slot_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    guardian_id, student = _guardian(ctx), service.need_child(db, ctx, student_id)
    slot = db.scalars(select(MeetingSlot).where(MeetingSlot.id == slot_id).with_for_update()).first()
    meeting = db.get(MeetingDay, slot.meeting_id) if slot else None
    if slot is None or meeting is None or not meeting.is_open or slot.starts_at < datetime.now(UTC):
        raise not_found("Meeting time")
    if slot.student_id:
        raise conflict("Someone has just taken this time. Choose another.", "slot_taken")
    if db.scalar(select(MeetingSlot.id).where(MeetingSlot.meeting_id == meeting.id, MeetingSlot.guardian_id == guardian_id, MeetingSlot.starts_at == slot.starts_at)):
        raise conflict("You already have another meeting at this time.")
    for old in db.scalars(select(MeetingSlot).where(MeetingSlot.meeting_id == meeting.id, MeetingSlot.employee_id == slot.employee_id, MeetingSlot.student_id == student_id)):
        old.student_id = old.guardian_id = old.booked_at = None
    slot.student_id, slot.guardian_id, slot.booked_at = student.id, guardian_id, datetime.now(UTC)
    db.flush()
    return row_dict(slot)


@router.post("/{student_id}/meetings/{slot_id}/cancel", status_code=204)
def cancel_slot(student_id: uuid.UUID, slot_id: uuid.UUID, db: Db, ctx: Member) -> None:
    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    slot = db.scalars(select(MeetingSlot).where(MeetingSlot.id == slot_id, MeetingSlot.student_id == student_id).with_for_update()).first()
    if slot is None or slot.starts_at < datetime.now(UTC):
        raise not_found("Meeting")
    slot.student_id = slot.guardian_id = slot.booked_at = None


@router.get("/{student_id}/complaints")
def my_complaints(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    from app.modules.communication.router import complaint_detail

    service.need_child(db, ctx, student_id)
    return [complaint_detail(db, c, staff=False) for c in db.scalars(select(Complaint).where(Complaint.raised_by == ctx.user_id).order_by(Complaint.created_at.desc()))]


@router.post("/{student_id}/complaints", status_code=201)
def complain(student_id: uuid.UUID, body: ComplaintBody, db: Db, ctx: Member) -> dict[str, Any]:
    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    return row_dict(complaints.raise_complaint(db, ctx, body.model_dump() | {"student_id": student_id}))


# Privacy ---------------------------------------------------------------------------------------------------

@router.get("/{student_id}/privacy")
def privacy(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    latest: dict[str, ConsentRecord] = {}
    for record in db.scalars(select(ConsentRecord).where(ConsentRecord.student_id == student_id).order_by(ConsentRecord.recorded_on)):
        latest[record.purpose] = record
    return {"consents": [{"purpose": p, "given": r.given and r.withdrawn_at is None, "recorded_on": r.recorded_on, "method": r.method} for p, r in latest.items()],
            "requests": [row_dict(r) for r in db.scalars(select(DataRequest).where(DataRequest.student_id == student_id, DataRequest.requested_by == ctx.user_id).order_by(DataRequest.created_at.desc()))]}


@router.post("/{student_id}/privacy/consent", status_code=204)
def set_consent(student_id: uuid.UUID, body: ConsentBody, db: Db, ctx: Member) -> None:
    """Consent is a history, never an edit: each choice adds a new record."""
    guardian_id = _guardian(ctx)
    service.need_child(db, ctx, student_id)
    now = datetime.now(UTC)
    db.add(ConsentRecord(student_id=student_id, guardian_id=guardian_id, purpose=body.purpose, given=body.given, method="portal", recorded_on=now, withdrawn_at=None if body.given else now))
    audit(db, ctx, "privacy.consent", "students", student_id, summary=f"{'Gave' if body.given else 'Withdrew'} consent for {body.purpose.replace('_', ' ')}")


@router.post("/{student_id}/privacy/requests", status_code=201)
def ask_privacy(student_id: uuid.UUID, body: RequestBody, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.communication.service import notify, users_with_permission

    _guardian(ctx)
    service.need_child(db, ctx, student_id)
    if db.scalar(select(DataRequest.id).where(DataRequest.student_id == student_id, DataRequest.requested_by == ctx.user_id, DataRequest.kind == body.kind, DataRequest.status.in_(("open", "in_progress")))):
        raise invalid("You already have an open request of this kind.", kind="Already open.")
    row = DataRequest(kind=body.kind, student_id=student_id, requested_by=ctx.user_id, requester_name=ctx.name, details=body.details, due_on=datetime.now(UTC) + timedelta(days=90))
    db.add(row)
    db.flush()
    notify(db, users_with_permission(db, "privacy.write"), "approval", f"Privacy request: {body.kind.replace('_', ' ')}", f"From {ctx.name}. Answer by {row.due_on:%d %b %Y}.", "/app/privacy")
    audit(db, ctx, "privacy.request", "data_requests", row.id, summary=f"Asked for {body.kind.replace('_', ' ')}")
    return row_dict(row)
