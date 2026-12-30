"""School reports. Each one is a title, a permission and a function that returns columns and rows."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Response
from sqlalchemy import case, func, literal_column, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.db import Session
from app.core.errors import invalid, not_found
from app.core.export import table_response
from app.modules.academics.models import SchoolClass, Section
from app.modules.academics.service import current_year, section_names
from app.modules.admissions.models import Application, Enquiry
from app.modules.attendance.models import AttendanceRecord, AttendanceSession, StaffAttendance
from app.modules.attendance.service import WORTH
from app.modules.fees.models import ConcessionType, FeeInvoice, FeeInvoiceLine, Payment, StudentConcession
from app.modules.hr.models import PayrollRun
from app.modules.inventory.models import Item, ItemCategory
from app.modules.library.models import Book, BookCategory, BookCopy, Loan
from app.modules.people.models import Department, Employee, Enrolment, Student
from app.modules.reports import dashboards
from app.modules.transport.models import Route, TransportAllocation, Vehicle

router = APIRouter(tags=["Reports"])


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    kind: str = "text"  # text, number, money, percent or date


@dataclass(frozen=True)
class Report:
    key: str
    title: str
    group: str
    permission: str
    about: str
    columns: tuple[Column, ...]
    rows: Callable[[Session, date, date], list[dict[str, Any]]]
    dated: bool = False
    chart: tuple[str, str] | None = None  # (label column, value column)


def _strength(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    girls, boys = (func.count().filter(Student.gender == g) for g in ("female", "male"))
    return [{"class": c, "section": s, "girls": g, "boys": b, "total": t, "capacity": cap, "filled": round(t * 100 / cap, 1) if cap else None} for c, s, g, b, t, cap in db.execute(
        select(SchoolClass.name, Section.name, girls, boys, func.count(), Section.capacity).join(Section, Section.class_id == SchoolClass.id).join(Enrolment, Enrolment.section_id == Section.id).join(Student, Student.id == Enrolment.student_id)
        .where(Enrolment.academic_year_id == current_year(db).id, Enrolment.status == "enrolled").group_by(SchoolClass.id, SchoolClass.name, SchoolClass.level, Section.id, Section.name, Section.position, Section.capacity).order_by(SchoolClass.level, Section.position, Section.name))]


def _admissions(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    enquiries = dict(db.execute(select(Enquiry.source, func.count()).where(func.date(Enquiry.created_at).between(start, end)).group_by(Enquiry.source)).tuples().all())
    source = func.coalesce(Enquiry.source, literal_column("'website'"))
    applied = {s: (n, e) for s, n, e in db.execute(select(source, func.count(), func.count().filter(Application.status == "enrolled")).select_from(Application).outerjoin(Enquiry, Enquiry.id == Application.enquiry_id)
               .where(func.date(Application.created_at).between(start, end)).group_by(source))}
    return [{"source": s.replace("_", " ").capitalize(), "enquiries": enquiries.get(s, 0), "applications": applied.get(s, (0, 0))[0], "enrolled": applied.get(s, (0, 0))[1]} for s in sorted(set(enquiries) | set(applied))]


def _attendance(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    names = section_names(db)
    rows = db.execute(select(AttendanceSession.section_id, func.count(func.distinct(AttendanceRecord.date)), func.count(), func.sum(WORTH), func.count().filter(AttendanceRecord.status == "absent"), func.count().filter(AttendanceRecord.status == "late"))
                      .join(AttendanceRecord, AttendanceRecord.session_id == AttendanceSession.id).where(AttendanceRecord.is_daily, AttendanceRecord.date.between(start, end)).group_by(AttendanceSession.section_id))
    return sorted(({"section": names[s], "days": d, "absences": a, "late": late, "percent": round(float(w) * 100 / n, 1)} for s, d, n, w, a, late in rows), key=lambda r: r["percent"])


def _staff_attendance(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    worth = case((StaffAttendance.status.in_(("present", "late")), 1.0), (StaffAttendance.status == "half_day", 0.5), else_=0.0)
    return [{"name": n, "department": d or "", "days": t, "absent": a, "leave": lv, "late": late, "percent": round(float(w) * 100 / t, 1)} for n, d, t, a, lv, late, w in db.execute(
        select(Employee.full_name, Department.name, func.count(), func.count().filter(StaffAttendance.status == "absent"), func.count().filter(StaffAttendance.status == "leave"), func.count().filter(StaffAttendance.status == "late"), func.sum(worth))
        .join(StaffAttendance, StaffAttendance.employee_id == Employee.id).outerjoin(Department, Department.id == Employee.department_id).where(StaffAttendance.date.between(start, end)).group_by(Employee.id, Employee.full_name, Department.name).order_by(Employee.full_name))]


def _subjects(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    data = dashboards.latest_results(db)
    return [{"exam": data["exam"], **s} for s in data["subjects"]] if data else []


def _sections(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    data = dashboards.latest_results(db)
    return [{"exam": data["exam"], **s} for s in data["sections"]] if data else []


def _outstanding(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    owed = FeeInvoice.total_paise - FeeInvoice.paid_paise
    return [{"class": c, "students": n, "billed_paise": int(b), "collected_paise": int(p), "due_paise": int(b - p), "overdue_paise": int(o or 0), "collected": round(int(p) * 100 / int(b), 1) if b else None} for c, n, b, p, o in db.execute(
        select(SchoolClass.name, func.count(func.distinct(FeeInvoice.student_id)), func.sum(FeeInvoice.total_paise), func.sum(FeeInvoice.paid_paise), func.sum(owed).filter(FeeInvoice.due_on < date.today()))
        .join(Enrolment, Enrolment.class_id == SchoolClass.id).join(FeeInvoice, (FeeInvoice.student_id == Enrolment.student_id) & (FeeInvoice.academic_year_id == Enrolment.academic_year_id))
        .where(Enrolment.academic_year_id == current_year(db).id, FeeInvoice.status != "cancelled").group_by(SchoolClass.id, SchoolClass.name, SchoolClass.level).order_by(SchoolClass.level))]


def _collection(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    return [{"date": d, "receipts": n, "cash_paise": int(c or 0), "other_paise": int(o or 0), "total_paise": int((c or 0) + (o or 0))} for d, n, c, o in db.execute(
        select(Payment.received_on, func.count(), func.sum(Payment.amount_paise - Payment.refunded_paise).filter(Payment.mode == "cash"), func.sum(Payment.amount_paise - Payment.refunded_paise).filter(Payment.mode != "cash"))
        .where(Payment.status == "received", Payment.received_on.between(start, end)).group_by(Payment.received_on).order_by(Payment.received_on.desc()))]


def _concessions(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    given = select(FeeInvoice.student_id, func.sum(FeeInvoiceLine.concession_paise).label("amount")).join(FeeInvoiceLine, FeeInvoiceLine.invoice_id == FeeInvoice.id).where(FeeInvoice.academic_year_id == current_year(db).id, FeeInvoice.status != "cancelled").group_by(FeeInvoice.student_id).subquery()
    return [{"concession": n, "kind": k.replace("_", " ").capitalize(), "students": c, "amount_paise": int(a or 0)} for n, k, c, a in db.execute(select(ConcessionType.name, ConcessionType.kind, func.count(func.distinct(StudentConcession.student_id)), func.sum(given.c.amount))
            .join(StudentConcession, StudentConcession.concession_type_id == ConcessionType.id).outerjoin(given, given.c.student_id == StudentConcession.student_id).where(StudentConcession.status == "approved", StudentConcession.academic_year_id == current_year(db).id).group_by(ConcessionType.id, ConcessionType.name, ConcessionType.kind))]


def _payroll(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    return [{"month": r.month, "status": r.status.capitalize(), "gross_paise": r.gross_paise, "deduction_paise": r.deduction_paise, "net_paise": r.net_paise} for r in db.scalars(select(PayrollRun).order_by(PayrollRun.month.desc()).limit(24))]


def _library(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    copies = dict(db.execute(select(Book.category_id, func.count(BookCopy.id)).join(BookCopy, BookCopy.book_id == Book.id).group_by(Book.category_id)).tuples().all())
    return [{"category": n or "No category", "titles": t, "copies": copies.get(i, 0), "loans": ln} for i, n, t, ln in db.execute(select(Book.category_id, BookCategory.name, func.count(func.distinct(Book.id)), func.count(func.distinct(Loan.id)))
            .outerjoin(BookCategory, BookCategory.id == Book.category_id).outerjoin(BookCopy, BookCopy.book_id == Book.id).outerjoin(Loan, (Loan.copy_id == BookCopy.id) & Loan.issued_on.between(start, end)).group_by(Book.category_id, BookCategory.name).order_by(func.count(func.distinct(Loan.id)).desc()))]


def _transport(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    return [{"route": r, "vehicle": v or "", "students": n, "seats": s, "filled": round(n * 100 / s, 1) if s else None} for r, v, s, n in db.execute(select(Route.name, Vehicle.name, Vehicle.seats, func.count(TransportAllocation.id).filter(TransportAllocation.is_active))
            .outerjoin(Vehicle, Vehicle.id == Route.vehicle_id).outerjoin(TransportAllocation, (TransportAllocation.route_id == Route.id) & (TransportAllocation.academic_year_id == current_year(db).id)).group_by(Route.id, Route.name, Vehicle.name, Vehicle.seats).order_by(Route.name))]


def _stock(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    return [{"code": i.code, "item": i.name, "category": c or "", "on_hand": float(i.on_hand), "unit": i.unit, "reorder_level": float(i.reorder_level), "state": "Reorder" if i.on_hand <= i.reorder_level else "Enough"} for i, c in db.execute(
        select(Item, ItemCategory.name).outerjoin(ItemCategory, ItemCategory.id == Item.category_id).where(Item.is_active).order_by(Item.on_hand - Item.reorder_level))]


C = Column
REPORTS = {r.key: r for r in (
    Report("strength", "Student strength", "Students", "students.read", "Girls, boys and seats in every section", (C("class", "Class"), C("section", "Section"), C("girls", "Girls", "number"), C("boys", "Boys", "number"), C("total", "Total", "number"), C("capacity", "Seats", "number"), C("filled", "Filled", "percent")), _strength),
    Report("admissions", "Admissions by source", "Students", "admissions.read", "Where enquiries come from and how many enrol", (C("source", "Source"), C("enquiries", "Enquiries", "number"), C("applications", "Applications", "number"), C("enrolled", "Enrolled", "number")), _admissions, True, ("source", "applications")),
    Report("attendance", "Attendance by section", "Attendance", "attendance.read", "Lowest attendance first", (C("section", "Section"), C("days", "Days marked", "number"), C("absences", "Absences", "number"), C("late", "Late", "number"), C("percent", "Attendance", "percent")), _attendance, True, ("section", "percent")),
    Report("staff_attendance", "Staff attendance", "Attendance", "hr.read", "Presence, leave and lateness for each person", (C("name", "Name"), C("department", "Department"), C("days", "Days", "number"), C("absent", "Absent", "number"), C("leave", "Leave", "number"), C("late", "Late", "number"), C("percent", "Attendance", "percent")), _staff_attendance, True),
    Report("subjects", "Subject performance", "Examinations", "exams.read", "The latest published examination, weakest subject first", (C("exam", "Examination"), C("subject", "Subject"), C("average", "Average", "percent"), C("highest", "Highest", "percent"), C("lowest", "Lowest", "percent"), C("pass_percent", "Passed", "percent")), _subjects, False, ("subject", "average")),
    Report("sections", "Section performance", "Examinations", "exams.read", "The latest published examination by section", (C("exam", "Examination"), C("section", "Section"), C("students", "Students", "number"), C("average", "Average", "percent"), C("pass_percent", "Passed", "percent")), _sections, False, ("section", "average")),
    Report("outstanding", "Fees by class", "Finance", "fees.read", "Billed, collected and overdue for the year", (C("class", "Class"), C("students", "Students", "number"), C("billed_paise", "Billed", "money"), C("collected_paise", "Collected", "money"), C("due_paise", "Due", "money"), C("overdue_paise", "Overdue", "money"), C("collected", "Collected", "percent")), _outstanding, False, ("class", "due_paise")),
    Report("collection", "Daily collection", "Finance", "fees.read", "Receipts day by day", (C("date", "Date", "date"), C("receipts", "Receipts", "number"), C("cash_paise", "Cash", "money"), C("other_paise", "Other", "money"), C("total_paise", "Total", "money")), _collection, True),
    Report("concessions", "Concessions given", "Finance", "fees.read", "Approved discounts and scholarships this year", (C("concession", "Concession"), C("kind", "Type"), C("students", "Students", "number"), C("amount_paise", "Amount", "money")), _concessions),
    Report("payroll", "Payroll by month", "Finance", "payroll.read", "Gross, deductions and net pay", (C("month", "Month", "date"), C("status", "Status"), C("gross_paise", "Gross", "money"), C("deduction_paise", "Deductions", "money"), C("net_paise", "Net", "money")), _payroll),
    Report("library", "Library use", "Departments", "library.read", "Stock and loans by category", (C("category", "Category"), C("titles", "Titles", "number"), C("copies", "Copies", "number"), C("loans", "Loans", "number")), _library, True, ("category", "loans")),
    Report("transport", "Transport seats", "Departments", "transport.read", "How full each route is", (C("route", "Route"), C("vehicle", "Vehicle"), C("students", "Students", "number"), C("seats", "Seats", "number"), C("filled", "Filled", "percent")), _transport, False, ("route", "students")),
    Report("stock", "Stock levels", "Departments", "inventory.read", "Items closest to running out first", (C("code", "Code"), C("item", "Item"), C("category", "Category"), C("on_hand", "In stock", "number"), C("unit", "Unit"), C("reorder_level", "Reorder at", "number"), C("state", "State")), _stock),
)}


@router.get("/dashboard")
def dashboard(db: Db, ctx: Member) -> dict[str, Any]:
    return dashboards.build(db, ctx)


@router.get("/approvals")
def approvals(db: Db, ctx: Member) -> list[dict[str, Any]]:
    return dashboards.approvals(db, ctx)


@router.get("/reports", dependencies=[require("reports.read")])
def list_reports(ctx: Member) -> list[dict[str, Any]]:
    return [{"key": r.key, "title": r.title, "group": r.group, "about": r.about, "dated": r.dated} for r in REPORTS.values() if ctx.can(r.permission)]


def _run(db: Session, ctx: Ctx, key: str, start: date | None, end: date | None) -> tuple[Report, list[dict[str, Any]], date, date]:
    report = REPORTS.get(key)
    if report is None or not ctx.can(report.permission):
        raise not_found("Report")
    if ctx.scope != "school":
        raise not_found("Report")
    end = end or date.today()
    start = start or max(end - timedelta(days=90), current_year(db).starts_on)
    if start > end:
        raise invalid("The period ends before it starts.", end="Must be later.")
    return report, report.rows(db, start, end), start, end


@router.get("/reports/{key}", dependencies=[require("reports.read")])
def read_report(key: str, db: Db, ctx: Member, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    report, rows, start, end = _run(db, ctx, key, start, end)
    return {"key": key, "title": report.title, "about": report.about, "dated": report.dated, "start": start, "end": end, "columns": [vars(c) for c in report.columns], "rows": rows, "chart": report.chart}


@router.get("/reports/{key}/export", dependencies=[require("reports.export")])
def export_report(key: str, db: Db, ctx: Member, start: date | None = None, end: date | None = None, format: Literal["xlsx", "csv", "pdf"] = "xlsx") -> Response:
    report, rows, start, end = _run(db, ctx, key, start, end)
    audit(db, ctx, "reports.export", "reports", summary=f"Exported {report.title}")
    if format == "pdf":
        from app.core.export import pdf_response, render_pdf
        from app.modules.tenancy.models import Tenant

        return pdf_response(report.title, render_pdf("report.html", school=db.get_one(Tenant, ctx.tenant), report=report, rows=rows, start=start, end=end))
    table = [[(r.get(c.key) or 0) / 100 if c.kind == "money" else r.get(c.key) for c in report.columns] for r in rows]
    return table_response(report.title, [f"{c.label} (₹)" if c.kind == "money" else (f"{c.label} (%)" if c.kind == "percent" else c.label) for c in report.columns], table, format)


@router.get("/analytics/students/{student_id}", dependencies=[require("students.read")])
def student_progress(student_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    """One student's percentage across published examinations."""
    from app.modules.academics.service import need_student
    from app.modules.portal.service import results_of

    return [{"exam": r["exam"], "percent": r["percent"], "grade": r["grade"], "published_at": r["published_at"]} for r in reversed(results_of(db, need_student(db, ctx, student_id))["exams"])]
