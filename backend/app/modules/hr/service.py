import calendar
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import cache
from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.export import rupees
from app.modules.academics.service import current_year, working_days
from app.modules.attendance.models import StaffAttendance
from app.modules.communication.service import notify, users_with_permission
from app.modules.hr.models import LeaveRequest, LeaveType, PayrollRun, Payslip, PayslipLine, SalaryComponent, SalaryLine, SalaryStructure
from app.modules.people.models import Employee

UNPAID_WEIGHT = {"absent": Decimal(1), "half_day": Decimal("0.5")}


def month_end(first: date) -> date:
    return first.replace(day=calendar.monthrange(first.year, first.month)[1])


# Leave -----------------------------------------------------------------------------------------------------

def leave_balances(db: Session, employee_id: uuid.UUID) -> list[dict[str, Any]]:
    year = current_year(db)
    used: dict[uuid.UUID, dict[str, Decimal]] = defaultdict(dict)
    for type_id, status, days in db.execute(select(LeaveRequest.leave_type_id, LeaveRequest.status, func.sum(LeaveRequest.days)).where(
            LeaveRequest.employee_id == employee_id, LeaveRequest.status.in_(("approved", "pending")), LeaveRequest.from_date.between(year.starts_on, year.ends_on)).group_by(LeaveRequest.leave_type_id, LeaveRequest.status)):
        used[type_id][status] = days
    return [{"leave_type_id": t.id, "name": t.name, "code": t.code, "is_paid": t.is_paid, "allowed": float(t.days_per_year), "used": float(used[t.id].get("approved", 0)),
             "pending": float(used[t.id].get("pending", 0)), "left": float(t.days_per_year - used[t.id].get("approved", Decimal(0)) - used[t.id].get("pending", Decimal(0)))}
            for t in db.scalars(select(LeaveType).where(LeaveType.is_active).order_by(LeaveType.name))]


def request_leave(db: Session, ctx: Ctx, employee: Employee, type_id: uuid.UUID, start: date, end: date, half_day: bool, reason: str) -> LeaveRequest:
    kind = db.get(LeaveType, type_id)
    if kind is None or not kind.is_active:
        raise invalid("Choose a leave type.", leave_type_id="Not available.")
    if end < start or (half_day and start != end):
        raise invalid("Check the dates.", to_date="A half day is a single date." if half_day else "Must not be before the first day.")
    db.scalars(select(Employee).where(Employee.id == employee.id).with_for_update()).one()
    if db.scalar(select(LeaveRequest.id).where(LeaveRequest.employee_id == employee.id, LeaveRequest.status.in_(("pending", "approved")), LeaveRequest.from_date <= end, LeaveRequest.to_date >= start)):
        raise conflict("There is already a leave request for some of these days.")
    days = Decimal("0.5") if half_day else Decimal(len(working_days(db, current_year(db), start, end)))
    if days == 0:
        raise invalid("The school is closed on these dates, so no leave is needed.", from_date="No working days.")
    if kind.is_paid:
        left = next(b["left"] for b in leave_balances(db, employee.id) if b["leave_type_id"] == kind.id)
        if float(days) > left:
            raise invalid(f"Only {left:g} days of {kind.name.lower()} are left this year.", leave_type_id="Not enough balance.")
    row = LeaveRequest(employee_id=employee.id, leave_type_id=type_id, from_date=start, to_date=end, is_half_day=half_day, days=days, reason=reason)
    db.add(row)
    db.flush()
    notify(db, users_with_permission(db, "hr.leave"), "approval", f"Leave request: {employee.full_name}", f"{kind.name}, {start:%d %b} to {end:%d %b}. {reason}", "/app/hr/leave")
    audit(db, ctx, "hr.leave_request", "leave_requests", row.id, summary=f"{employee.full_name} asked for {days:g} days of {kind.name.lower()}")
    return row


def decide_leave(db: Session, ctx: Ctx, request_id: uuid.UUID, approve: bool, note: str) -> LeaveRequest:
    row = db.scalars(select(LeaveRequest).where(LeaveRequest.id == request_id).with_for_update()).first()
    if row is None or row.status != "pending":
        raise conflict("This request has already been decided.")
    if row.employee_id == ctx.employee_id:
        raise forbidden("Someone else must decide your leave.")
    row.status, row.decided_by, row.decided_at, row.decision_note = "approved" if approve else "rejected", ctx.user_id, datetime.now(UTC), note
    employee = db.get_one(Employee, row.employee_id)
    if approve:
        existing = {a.date: a for a in db.scalars(select(StaffAttendance).where(StaffAttendance.employee_id == employee.id, StaffAttendance.date.between(row.from_date, row.to_date)))}
        for day in working_days(db, current_year(db), row.from_date, row.to_date):
            record = existing.get(day) or StaffAttendance(employee_id=employee.id, date=day)
            record.status, record.source = "half_day" if row.is_half_day else "leave", "leave"
            db.add(record)
    notify(db, [employee.user_id], "leave_decision", f"Your leave was {row.status}", f"{row.from_date:%d %b} to {row.to_date:%d %b}. {note}".strip(), "/app/my-leave")
    audit(db, ctx, "hr.leave", "leave_requests", row.id, summary=f"Leave {row.status} for {employee.full_name}")
    db.flush()
    return row


# Attendance ------------------------------------------------------------------------------------------------

def mark_staff(db: Session, ctx: Ctx, day: date, rows: list[dict[str, Any]]) -> int:
    if day > date.today():
        raise invalid("Attendance can't be marked for a future date.", date="In the future.")
    if db.scalar(select(PayrollRun.id).where(PayrollRun.month == day.replace(day=1), PayrollRun.status.in_(("approved", "paid")))):
        raise conflict("Payroll for this month is approved, so attendance is locked.")
    existing = {a.employee_id: a for a in db.scalars(select(StaffAttendance).where(StaffAttendance.date == day))}
    valid = set(db.scalars(select(Employee.id).where(Employee.deleted_at.is_(None))))
    for row in rows:
        if row["employee_id"] not in valid:
            raise invalid("A staff member was not found.", rows="Reload the page.")
        record = existing.get(row["employee_id"]) or StaffAttendance(employee_id=row["employee_id"], date=day)
        for name in ("status", "check_in", "check_out", "note"):
            setattr(record, name, row[name])
        record.source = "manual"
        db.add(record)
    db.flush()
    audit(db, ctx, "hr.attendance", "staff_attendance", summary=f"Marked {len(rows)} staff for {day:%d %b %Y}")
    return len(rows)


# Payroll ---------------------------------------------------------------------------------------------------

def structure_on(db: Session, day: date) -> dict[uuid.UUID, SalaryStructure]:
    """The salary in force for each employee on a date."""
    latest: dict[uuid.UUID, SalaryStructure] = {}
    for structure in db.scalars(select(SalaryStructure).where(SalaryStructure.effective_from <= day).order_by(SalaryStructure.effective_from, SalaryStructure.created_at)):
        latest[structure.employee_id] = structure
    return latest


def _round(value: Decimal) -> int:
    """To whole rupees, the way payslips are written, but returned in paise."""
    return int((value / 100).quantize(Decimal(1), ROUND_HALF_UP)) * 100


def pay_lines(rows: list[tuple[SalaryLine, SalaryComponent]], days_in_month: int, unpaid: Decimal) -> list[dict[str, Any]]:
    """Earnings are reduced for unpaid days. Percentages are taken on what was actually earned."""
    rows = sorted(rows, key=lambda r: (r[1].kind != "earning", r[1].method != "fixed", r[1].position))
    factor = max(Decimal(0), Decimal(days_in_month) - unpaid) / Decimal(days_in_month)
    lines, basic, gross = [], Decimal(0), Decimal(0)
    for line, component in rows:
        if component.method == "fixed":
            amount = Decimal(line.amount_paise)
            if component.is_prorated:
                amount *= factor
        else:
            amount = (basic if component.method == "percent_of_basic" else gross) * line.percent / 100
        amount = Decimal(_round(amount))
        if component.is_basic:
            basic += amount
        if component.kind == "earning":
            gross += amount
        lines.append({"name": component.name, "kind": component.kind, "amount_paise": int(amount), "position": component.position})
    return lines


def run_payroll(db: Session, ctx: Ctx, month: date) -> PayrollRun:
    """Calculates a draft. Running it again recalculates; nothing is final until it is approved."""
    month = month.replace(day=1)
    if month > date.today().replace(day=1):
        raise invalid("Payroll can't be run for a future month.", month="In the future.")
    with cache.lock(f"payroll:{ctx.tenant}:{month}", 120):
        run = db.scalars(select(PayrollRun).where(PayrollRun.month == month).with_for_update()).first()
        if run and run.status != "draft":
            raise conflict(f"Payroll for {month:%B %Y} is already {run.status}.")
        if run is None:
            run = PayrollRun(month=month)
            db.add(run)
            db.flush()
        for old in db.scalars(select(Payslip).where(Payslip.run_id == run.id)):
            db.delete(old)
        db.flush()
        end, days = month_end(month), calendar.monthrange(month.year, month.month)[1]
        structures = structure_on(db, end)
        lines: dict[uuid.UUID, list[tuple[SalaryLine, SalaryComponent]]] = defaultdict(list)
        for line, component in db.execute(select(SalaryLine, SalaryComponent).join(SalaryComponent, SalaryComponent.id == SalaryLine.component_id).where(SalaryLine.structure_id.in_([s.id for s in structures.values()]))):
            lines[line.structure_id].append((line, component))
        unpaid: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
        on_unpaid_leave = set()
        for employee_id, start, finish in db.execute(select(LeaveRequest.employee_id, LeaveRequest.from_date, LeaveRequest.to_date).join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id).where(
                LeaveRequest.status == "approved", LeaveType.is_paid.is_(False), LeaveRequest.from_date <= end, LeaveRequest.to_date >= month)):
            on_unpaid_leave |= {(employee_id, start + timedelta(days=n)) for n in range((finish - start).days + 1)}
        for record in db.scalars(select(StaffAttendance).where(StaffAttendance.date.between(month, end))):
            if (record.employee_id, record.date) in on_unpaid_leave:
                unpaid[record.employee_id] += Decimal("0.5") if record.status == "half_day" else Decimal(1)
            elif record.source != "leave":
                unpaid[record.employee_id] += UNPAID_WEIGHT.get(record.status, Decimal(0))
        totals, skipped = [0, 0, 0], []
        for employee in db.scalars(select(Employee).where(Employee.deleted_at.is_(None), Employee.joined_on <= end).order_by(Employee.employee_no)):
            if employee.left_on and employee.left_on < month:
                continue
            structure = structures.get(employee.id)
            if structure is None or not lines[structure.id]:
                skipped.append(employee.full_name)
                continue
            # Days before joining or after leaving are unpaid too.
            outside = max(0, (employee.joined_on - month).days) + (max(0, (end - employee.left_on).days) if employee.left_on else 0)
            missing = min(Decimal(days), unpaid[employee.id] + outside)
            parts = pay_lines(lines[structure.id], days, missing)
            gross = sum(p["amount_paise"] for p in parts if p["kind"] == "earning")
            deductions = min(gross, sum(p["amount_paise"] for p in parts if p["kind"] == "deduction"))
            slip = Payslip(run_id=run.id, employee_id=employee.id, days_in_month=days, unpaid_days=missing, gross_paise=gross, deduction_paise=deductions, net_paise=gross - deductions)
            db.add(slip)
            db.flush()
            db.add_all(PayslipLine(payslip_id=slip.id, **p) for p in parts)
            totals = [totals[0] + gross, totals[1] + deductions, totals[2] + gross - deductions]
        run.gross_paise, run.deduction_paise, run.net_paise = totals
        run.processed_by = ctx.user_id
        db.flush()
        audit(db, ctx, "payroll.run", "payroll_runs", run.id, summary=f"Calculated payroll for {month:%B %Y}: {rupees(run.net_paise)}", changes={"without_salary": [None, skipped]} if skipped else {})
        return run


def decide_payroll(db: Session, ctx: Ctx, run_id: uuid.UUID, action: str, paid_on: date | None) -> PayrollRun:
    run = db.scalars(select(PayrollRun).where(PayrollRun.id == run_id).with_for_update()).first()
    if run is None:
        raise not_found("Payroll")
    if action == "approve":
        if run.status != "draft":
            raise conflict("Only a draft can be approved.")
        if run.processed_by == ctx.user_id:
            raise forbidden("Someone else must approve the payroll you calculated.")
        if not run.net_paise:
            raise conflict("This payroll has no payslips.")
        run.status, run.approved_by, run.approved_at = "approved", ctx.user_id, datetime.now(UTC)
    else:
        if run.status != "approved":
            raise conflict("Approve the payroll before marking it as paid.")
        run.status, run.paid_on = "paid", paid_on or date.today()
        users = db.scalars(select(Employee.user_id).join(Payslip, Payslip.employee_id == Employee.id).where(Payslip.run_id == run.id))
        notify(db, users, "general", f"Your payslip for {run.month:%B %Y} is ready", "", "/app/my-payslips")
    audit(db, ctx, f"payroll.{action}", "payroll_runs", run.id, summary=f"Payroll for {run.month:%B %Y} is {run.status}")
    db.flush()
    return run


def set_salary(db: Session, ctx: Ctx, employee_id: uuid.UUID, effective_from: date, rows: list[dict[str, Any]], note: str) -> SalaryStructure:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise not_found("Staff member")
    components = {c.id: c for c in db.scalars(select(SalaryComponent).where(SalaryComponent.is_active))}
    if not any(r["component_id"] in components and components[r["component_id"]].is_basic for r in rows):
        raise invalid("Include the basic pay.", lines="Basic pay is required.")
    if db.scalar(select(PayrollRun.id).where(PayrollRun.month >= effective_from.replace(day=1), PayrollRun.status != "draft")):
        raise conflict("Payroll is already approved for that month. Choose a later start date.")
    structure = SalaryStructure(employee_id=employee_id, effective_from=effective_from, note=note)
    db.add(structure)
    db.flush()
    for row in rows:
        component = components.get(row["component_id"])
        if component is None:
            raise invalid("Choose components from the list.", lines="Unknown component.")
        db.add(SalaryLine(structure_id=structure.id, component_id=component.id, amount_paise=row["amount_paise"] if component.method == "fixed" else 0, percent=row["percent"] if component.method != "fixed" else 0))
    db.flush()
    audit(db, ctx, "payroll.salary", "salary_structures", structure.id, summary=f"Set salary for {employee.full_name} from {effective_from:%d %b %Y}")
    return structure
