"""Home-page data for each portal. Every number is counted from the school's records when asked for."""

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.context import Ctx
from app.core.crud import row_dict
from app.modules.academics import service as academics
from app.modules.academics.models import AcademicYear, CalendarEvent, LessonPlan, Section
from app.modules.admissions.models import Application, Enquiry
from app.modules.attendance import service as attendance
from app.modules.attendance.models import AttendanceCorrection, AttendanceSession, StaffAttendance, StudentLeave
from app.modules.communication.models import Announcement, Complaint
from app.modules.exams.models import Exam, ExamResult, Revaluation
from app.modules.fees import service as fees
from app.modules.fees.models import Expense, Payment, Refund, StudentConcession
from app.modules.hr.models import LeaveRequest, PayrollRun
from app.modules.inventory.models import PurchaseRequest
from app.modules.lms.models import Assignment, Course, Discussion, Quiz, QuizAttempt, Submission
from app.modules.people.models import Employee, Enrolment, Student


def _count(db: Session, model: Any, *where: Any) -> int:
    return db.scalar(select(func.count(model.id)).where(*where)) or 0


def approvals(db: Session, ctx: Ctx) -> list[dict[str, Any]]:
    """Everything waiting for this person's decision. Their own requests are left out."""
    checks: tuple[tuple[str, str, str, Any], ...] = (
        ("attendance.approve", "Attendance corrections", "/app/attendance/corrections", lambda: _count(db, AttendanceCorrection, AttendanceCorrection.status == "pending", AttendanceCorrection.requested_by != ctx.user_id)),
        ("hr.leave", "Staff leave", "/app/hr/leave", lambda: _count(db, LeaveRequest, LeaveRequest.status == "pending", LeaveRequest.employee_id != ctx.employee_id if ctx.employee_id else LeaveRequest.id.is_not(None))),
        ("fees.approve", "Refunds", "/app/fees/approvals", lambda: _count(db, Refund, Refund.status == "requested", Refund.requested_by != ctx.user_id)),
        ("fees.approve", "Fee concessions", "/app/fees/approvals", lambda: _count(db, StudentConcession, StudentConcession.status == "pending", StudentConcession.requested_by != ctx.user_id)),
        ("finance.approve", "Expenses", "/app/expenses?status=pending", lambda: _count(db, Expense, Expense.status == "pending", Expense.recorded_by != ctx.user_id)),
        ("communication.approve", "Circulars", "/app/circulars?status=pending", lambda: _count(db, Announcement, Announcement.status == "pending", Announcement.author_id != ctx.user_id)),
        ("academics.write", "Lesson plans", "/app/lesson-plans?status=submitted", lambda: _count(db, LessonPlan, LessonPlan.status == "submitted")),
        ("exams.publish", "Results to approve", "/app/exams", lambda: _count(db, Exam, Exam.status.in_(("review", "approved")))),
        ("exams.manage", "Recheck requests", "/app/exams/rechecks", lambda: _count(db, Revaluation, Revaluation.status == "requested")),
        ("payroll.approve", "Payroll", "/app/payroll", lambda: _count(db, PayrollRun, PayrollRun.status == "draft", PayrollRun.net_paise > 0, PayrollRun.processed_by != ctx.user_id)),
        ("inventory.approve", "Purchase requests", "/app/inventory/requests?status=pending", lambda: _count(db, PurchaseRequest, PurchaseRequest.status == "pending", PurchaseRequest.requested_by != ctx.user_id)),
        ("admissions.approve", "Applications to decide", "/app/admissions?status=under_review,assessment", lambda: _count(db, Application, Application.status.in_(("under_review", "assessment")))),
    )
    return [{"label": label, "link": link, "count": n} for permission, label, link, count in checks if ctx.can(permission) and (n := count())]


def _year(db: Session) -> AcademicYear | None:
    return db.scalars(select(AcademicYear).where(AcademicYear.is_current)).first()


def _attendance_today(db: Session, ctx: Ctx) -> dict[str, Any]:
    rows = attendance.day_overview(db, ctx, date.today())
    marked = [r for r in rows if r["marked"]]
    here = sum(r["present"] + r["late"] + r["half_day"] for r in marked)
    total = sum(r["present"] + r["late"] + r["half_day"] + r["absent"] + r["leave"] for r in marked)
    return {"sections": len(rows), "marked": len(marked), "present": here, "absent": sum(r["absent"] for r in marked), "on_leave": sum(r["leave"] for r in marked), "percent": round(here * 100 / total, 1) if total else None,
            "waiting": [{"section_id": r["section_id"], "section": r["section"], "class_teacher": r["class_teacher"]} for r in rows if not r["marked"]][:12]}


def _staff_today(db: Session) -> dict[str, Any]:
    marks = dict(db.execute(select(StaffAttendance.status, func.count()).where(StaffAttendance.date == date.today()).group_by(StaffAttendance.status)).tuples().all())
    away = db.scalars(select(Employee.full_name).join(StaffAttendance, StaffAttendance.employee_id == Employee.id).where(StaffAttendance.date == date.today(), StaffAttendance.status.in_(("absent", "leave"))).order_by(Employee.full_name).limit(12))
    return {"total": _count(db, Employee, Employee.status != "left", Employee.deleted_at.is_(None)), "marked": bool(marks), "present": marks.get("present", 0) + marks.get("late", 0) + marks.get("half_day", 0), "away": list(away)}


def _collection(db: Session, days: int = 30) -> list[dict[str, Any]]:
    start = date.today() - timedelta(days=days - 1)
    found = {d: int(a) for d, a in db.execute(select(Payment.received_on, func.sum(Payment.amount_paise - Payment.refunded_paise)).where(Payment.status == "received", Payment.received_on >= start).group_by(Payment.received_on))}
    return [{"date": start + timedelta(days=n), "amount_paise": found.get(start + timedelta(days=n), 0)} for n in range(days)]


def latest_results(db: Session) -> dict[str, Any] | None:
    from app.modules.exams.service import analytics

    exam = db.scalars(select(Exam).where(Exam.status == "published").order_by(Exam.published_at.desc()).limit(1)).first()
    if exam is None:
        return None
    data = analytics(db, exam)
    return {"id": exam.id, "exam": exam.name, "average": data["average"], "pass_percent": data["pass_percent"], "sections": data["sections"], "subjects": data["subjects"]}


def _agenda(db: Session, year: AcademicYear | None, staff: bool = True) -> list[dict[str, Any]]:
    if year is None:
        return []
    query = select(CalendarEvent).where(CalendarEvent.academic_year_id == year.id, CalendarEvent.ends_on >= date.today())
    return [row_dict(e) for e in db.scalars((query if staff else query.where(CalendarEvent.staff_only.is_(False))).order_by(CalendarEvent.starts_on).limit(6))]


def _complaints(db: Session) -> dict[str, int]:
    live = Complaint.status.in_(("open", "in_progress"))
    return {"open": _count(db, Complaint, live), "overdue": _count(db, Complaint, live, Complaint.due_on < date.today())}


def school(db: Session, ctx: Ctx) -> dict[str, Any]:
    """Administrators and principals. The two pages arrange the same facts around different jobs."""
    year = _year(db)
    data: dict[str, Any] = {"students": _count(db, Student, Student.status == "active", Student.deleted_at.is_(None)), "approvals": approvals(db, ctx), "agenda": _agenda(db, year), "year": year.name if year else None}
    if year:
        data["new_students"] = _count(db, Student, Student.admitted_on >= date.today() - timedelta(days=30), Student.deleted_at.is_(None))
        if ctx.can("attendance.read"):
            data["attendance"] = _attendance_today(db, ctx)
            data["attendance_trend"] = attendance.trend(db, date.today() - timedelta(days=45), date.today())
        if ctx.can("fees.read"):
            data["fees"], data["collection"] = fees.summary(db, year), _collection(db)
        if ctx.can("admissions.read"):
            data["admissions"] = {"applications": _count(db, Application, Application.academic_year_id == year.id), "open": _count(db, Application, Application.status.not_in(("enrolled", "rejected", "withdrawn"))),
                                  "enquiries": _count(db, Enquiry, Enquiry.stage.in_(("new", "contacted", "visited"))), "follow_ups": _count(db, Enquiry, Enquiry.follow_up_on <= date.today(), Enquiry.stage.in_(("new", "contacted", "visited")))}
        if ctx.can("exams.read"):
            data["results"] = latest_results(db)
    if ctx.can("hr.read"):
        data["staff"] = _staff_today(db)
    if ctx.can("complaints.read"):
        data["complaints"] = _complaints(db)
    if ctx.can("students.read") and year:
        sizes = db.execute(select(Enrolment.section_id, func.count()).where(Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled").group_by(Enrolment.section_id)).tuples()
        capacity = dict(db.execute(select(Section.id, Section.capacity)).tuples().all())
        data["full_sections"] = [{"section": academics.section_names(db, [s])[s], "students": n, "capacity": capacity[s]} for s, n in sizes if n >= capacity[s]]
    return data


def teacher(db: Session, ctx: Ctx) -> dict[str, Any]:
    from app.modules.exams.service import my_sheets
    from app.modules.timetable.service import day_lessons

    year = _year(db)
    if year is None or ctx.employee_id is None:
        return {"lessons": [], "agenda": []}
    today, names = date.today(), academics.section_names(db)
    own = list(db.scalars(select(Section.id).where(Section.class_teacher_id == ctx.employee_id)))
    marked = set(db.scalars(select(AttendanceSession.section_id).where(AttendanceSession.date == today, AttendanceSession.period_id.is_(None), AttendanceSession.section_id.in_(own))))
    open_today = bool(academics.working_days(db, year, today, today)) if year.starts_on <= today <= year.ends_on else False
    courses = list(db.scalars(select(Course.id).where(Course.teacher_id == ctx.employee_id, Course.deleted_at.is_(None), Course.academic_year_id == year.id)))
    to_grade = [{"id": i, "title": t, "count": n} for i, t, n in db.execute(select(Assignment.id, Assignment.title, func.count(Submission.id)).join(Submission, Submission.assignment_id == Assignment.id).where(
        or_(Assignment.teacher_id == ctx.employee_id, Assignment.course_id.in_(courses)), Submission.status == "submitted", Assignment.deleted_at.is_(None)).group_by(Assignment.id, Assignment.title).order_by(func.min(Submission.submitted_at)).limit(8))]
    quizzes = [{"id": i, "title": t, "count": n} for i, t, n in db.execute(select(Quiz.id, Quiz.title, func.count(QuizAttempt.id)).join(QuizAttempt, QuizAttempt.quiz_id == Quiz.id).where(
        Quiz.course_id.in_(courses), QuizAttempt.status == "submitted").group_by(Quiz.id, Quiz.title).limit(8))]
    doubts = [{"id": d.id, "course_id": d.course_id, "title": d.title, "author": d.author_name, "at": d.created_at} for d in db.scalars(select(Discussion).where(
        Discussion.course_id.in_(courses), Discussion.kind == "doubt", Discussion.status == "open", Discussion.is_hidden.is_(False)).order_by(Discussion.created_at).limit(6))]
    leave = [row_dict(x) | {"student": n} for x, n in db.execute(select(StudentLeave, Student.full_name).join(Student, Student.id == StudentLeave.student_id).join(Enrolment, Enrolment.student_id == Student.id).where(
        StudentLeave.status == "pending", Enrolment.section_id.in_(own), Enrolment.status == "enrolled").limit(8))]
    return {"lessons": day_lessons(db, today, employee_id=ctx.employee_id), "school_open": open_today, "to_mark": [{"section_id": s, "section": names[s]} for s in own if s not in marked] if open_today else [],
            "marked": [names[s] for s in own if s in marked], "mark_sheets": [s for s in my_sheets(db, ctx) if s["status"] in ("pending", "in_progress", "returned")][:8], "to_grade": to_grade, "quizzes_to_grade": quizzes,
            "doubts": doubts, "leave_requests": leave, "agenda": _agenda(db, year)}


def accounts(db: Session, ctx: Ctx) -> dict[str, Any]:
    from app.modules.fees.models import FeeInvoice

    year = _year(db)
    if year is None:
        return {}
    today = date.today()
    aging = []
    for label, low, high in (("1 to 30 days", 1, 30), ("31 to 60 days", 31, 60), ("61 to 90 days", 61, 90), ("Over 90 days", 91, 10_000)):
        amount, count = db.execute(select(func.coalesce(func.sum(FeeInvoice.total_paise - FeeInvoice.paid_paise), 0), func.count(func.distinct(FeeInvoice.student_id))).where(
            FeeInvoice.status.in_(fees.OPEN), FeeInvoice.due_on <= today - timedelta(days=low), FeeInvoice.due_on >= today - timedelta(days=high))).one()
        aging.append({"label": label, "amount_paise": int(amount), "students": count})
    modes = [{"mode": m, "amount_paise": int(a), "count": n} for m, a, n in db.execute(select(Payment.mode, func.sum(Payment.amount_paise), func.count()).where(Payment.received_on == today, Payment.status == "received").group_by(Payment.mode))]
    return {"fees": fees.summary(db, year), "collection": _collection(db), "aging": aging, "today_by_mode": modes, "refunds_waiting": _count(db, Refund, Refund.status == "requested"),
            "concessions_waiting": _count(db, StudentConcession, StudentConcession.status == "pending"), "expenses_waiting": _count(db, Expense, Expense.status == "pending")}


def hr(db: Session, ctx: Ctx) -> dict[str, Any]:
    today = date.today()
    run = db.scalars(select(PayrollRun).order_by(PayrollRun.month.desc()).limit(1)).first()
    types = dict(db.execute(select(Employee.employment_type, func.count()).where(Employee.status != "left", Employee.deleted_at.is_(None)).group_by(Employee.employment_type)).tuples().all())
    joiners = [{"id": e.id, "name": e.full_name, "joined_on": e.joined_on} for e in db.scalars(select(Employee).where(Employee.joined_on >= today - timedelta(days=60), Employee.deleted_at.is_(None)).order_by(Employee.joined_on.desc()).limit(6))]
    waiting = [row_dict(r) | {"employee": n} for r, n in db.execute(select(LeaveRequest, Employee.full_name).join(Employee, Employee.id == LeaveRequest.employee_id).where(LeaveRequest.status == "pending").order_by(LeaveRequest.from_date).limit(8))]
    soon = [row_dict(r) | {"employee": n} for r, n in db.execute(select(LeaveRequest, Employee.full_name).join(Employee, Employee.id == LeaveRequest.employee_id).where(LeaveRequest.status == "approved", LeaveRequest.to_date >= today).order_by(LeaveRequest.from_date).limit(8))]
    return {"staff": _staff_today(db), "leave_waiting": waiting, "leave_upcoming": soon, "types": types, "joiners": joiners, "payroll": row_dict(run) if run and ctx.can("payroll.read") else None}


def exams(db: Session, ctx: Ctx) -> dict[str, Any]:
    from app.modules.exams.service import my_sheets

    year = _year(db)
    if year is None:
        return {"exams": []}
    sheets = my_sheets(db, ctx)
    counts: dict[str, int] = {}
    for sheet in sheets:
        counts[sheet["status"]] = counts.get(sheet["status"], 0) + 1
    return {"exams": [row_dict(e) for e in db.scalars(select(Exam).where(Exam.academic_year_id == year.id).order_by(Exam.created_at.desc()).limit(8))], "sheets": counts,
            "to_verify": [s for s in sheets if s["status"] == "submitted"][:10], "late": [s for s in sheets if s["status"] in ("pending", "in_progress", "returned")][:10],
            "rechecks": _count(db, Revaluation, Revaluation.status == "requested"), "results": latest_results(db), "incomplete": _count(db, ExamResult, ExamResult.outcome == "incomplete")}


BUILDERS = {"admin": school, "principal": school, "teacher": teacher, "accounts": accounts, "hr": hr, "exams": exams}


def build(db: Session, ctx: Ctx) -> dict[str, Any]:
    if builder := BUILDERS.get(ctx.portal):
        return builder(db, ctx)
    return {"approvals": approvals(db, ctx), "agenda": _agenda(db, _year(db))}


def my_sections(db: Session, ctx: Ctx) -> set[uuid.UUID]:
    return academics.assigned_sections(db, ctx.employee_id)
