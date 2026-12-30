import uuid
from datetime import date, time
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.export import pdf_response, render_pdf, table_response
from app.modules.attendance.models import StaffAttendance
from app.modules.hr import service
from app.modules.hr.models import LeaveRequest, LeaveType, PayrollRun, Payslip, PayslipLine, SalaryComponent, SalaryLine, SalaryStructure
from app.modules.people.models import Department, Designation, Employee
from app.modules.tenancy.models import Tenant

router = APIRouter()
describe(LeaveType, lambda t: t.name, ("name", "code"))
describe(SalaryComponent, lambda t: t.name, ("name", "code"), "payroll.read")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LeaveBody(Body):
    leave_type_id: uuid.UUID
    from_date: date
    to_date: date
    is_half_day: bool = False
    reason: Annotated[str, Field(min_length=3, max_length=400)]
    # HR can record leave for someone else.
    employee_id: uuid.UUID | None = None


class Decision(Body):
    approve: bool
    note: Annotated[str, Field(max_length=300)] = ""


class StaffMark(Body):
    employee_id: uuid.UUID
    status: Literal["present", "absent", "late", "half_day", "leave"]
    check_in: time | None = None
    check_out: time | None = None
    note: Annotated[str, Field(max_length=160)] = ""


class StaffDay(Body):
    date: date
    rows: Annotated[list[StaffMark], Field(min_length=1, max_length=1000)]


class SalaryRow(Body):
    component_id: uuid.UUID
    amount_paise: Annotated[int, Field(ge=0, le=1_000_000_000)] = 0
    percent: Annotated[Decimal, Field(ge=0, le=100)] = Decimal(0)


class SalaryBody(Body):
    effective_from: date
    lines: Annotated[list[SalaryRow], Field(min_length=1, max_length=30)]
    note: Annotated[str, Field(max_length=200)] = ""


class Month(Body):
    month: date


class PayrollAction(Body):
    action: Literal["approve", "pay"]
    paid_on: date | None = None


def _me(db: Session, ctx: Ctx) -> Employee:
    employee = db.get(Employee, ctx.employee_id) if ctx.employee_id else None
    if employee is None:
        raise forbidden("Your account is not linked to a staff record.")
    return employee


# Leave -----------------------------------------------------------------------------------------------------

@router.get("/leave/mine", tags=["Leave"])
def my_leave(db: Db, ctx: Member) -> dict[str, Any]:
    employee = _me(db, ctx)
    names = {t.id: t.name for t in db.scalars(select(LeaveType))}
    return {"balances": service.leave_balances(db, employee.id), "requests": [row_dict(r) | {"leave_type": names[r.leave_type_id]} for r in db.scalars(
        select(LeaveRequest).where(LeaveRequest.employee_id == employee.id).order_by(LeaveRequest.from_date.desc()).limit(50))]}


@router.post("/leave", tags=["Leave"], status_code=201)
def request_leave(body: LeaveBody, db: Db, ctx: Member) -> dict[str, Any]:
    if body.employee_id and body.employee_id != ctx.employee_id:
        ctx.need("hr.write")
        employee = db.get(Employee, body.employee_id)
        if employee is None:
            raise not_found("Staff member")
    else:
        employee = _me(db, ctx)
    return row_dict(service.request_leave(db, ctx, employee, body.leave_type_id, body.from_date, body.to_date, body.is_half_day, body.reason))


@router.post("/leave/{request_id}/cancel", tags=["Leave"], status_code=204)
def cancel_leave(request_id: uuid.UUID, db: Db, ctx: Member) -> None:
    row = db.scalars(select(LeaveRequest).where(LeaveRequest.id == request_id).with_for_update()).first()
    if row is None or row.employee_id != ctx.employee_id:
        raise not_found("Leave request")
    if row.status != "pending":
        raise conflict("Only a waiting request can be cancelled. Speak to HR about approved leave.")
    row.status = "cancelled"
    audit(db, ctx, "hr.leave_cancel", "leave_requests", row.id, summary="Cancelled own leave request")


@router.get("/leave/requests", tags=["Leave"], dependencies=[require("hr.leave", "hr.read")])
def leave_requests(db: Db, ctx: Member, status: str = "pending") -> list[dict[str, Any]]:
    return [row_dict(r) | {"employee": name, "leave_type": kind, "own": r.employee_id == ctx.employee_id} for r, name, kind in db.execute(
        select(LeaveRequest, Employee.full_name, LeaveType.name).join(Employee, Employee.id == LeaveRequest.employee_id).join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .where(LeaveRequest.status == status).order_by(LeaveRequest.from_date.desc()).limit(200))]


@router.post("/leave/requests/{request_id}/decide", tags=["Leave"], dependencies=[require("hr.leave")])
def decide_leave(request_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.decide_leave(db, ctx, request_id, body.approve, body.note))


# Staff attendance ------------------------------------------------------------------------------------------

@router.get("/staff-attendance", tags=["Staff attendance"], dependencies=[require("hr.read", "hr.attendance")])
def staff_day(db: Db, on: date | None = None) -> dict[str, Any]:
    day = on or date.today()
    records = {a.employee_id: a for a in db.scalars(select(StaffAttendance).where(StaffAttendance.date == day))}
    people = db.execute(select(Employee.id, Employee.full_name, Employee.employee_no, Department.name.label("department")).outerjoin(Department, Department.id == Employee.department_id)
                        .where(Employee.deleted_at.is_(None), Employee.status != "left", Employee.joined_on <= day).order_by(Employee.full_name))
    return {"date": day, "marked": bool(records), "staff": [dict(p._mapping) | {
        "status": records[p.id].status if p.id in records else "present", "check_in": records[p.id].check_in if p.id in records else None,
        "check_out": records[p.id].check_out if p.id in records else None, "note": records[p.id].note if p.id in records else "", "source": records[p.id].source if p.id in records else None} for p in people]}


@router.post("/staff-attendance", tags=["Staff attendance"], dependencies=[require("hr.attendance")])
def mark_staff(body: StaffDay, db: Db, ctx: Member) -> dict[str, int]:
    return {"marked": service.mark_staff(db, ctx, body.date, [r.model_dump() for r in body.rows])}


@router.get("/staff-attendance/month", tags=["Staff attendance"], dependencies=[require("hr.read")])
def staff_month(month: date, db: Db) -> list[dict[str, Any]]:
    start = month.replace(day=1)
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for employee_id, status, count in db.execute(select(StaffAttendance.employee_id, StaffAttendance.status, func.count()).where(StaffAttendance.date.between(start, service.month_end(start))).group_by(StaffAttendance.employee_id, StaffAttendance.status)):
        counts.setdefault(employee_id, {})[status] = count
    return [{"id": e.id, "name": e.full_name, "employee_no": e.employee_no, **{m: counts.get(e.id, {}).get(m, 0) for m in ("present", "late", "half_day", "leave", "absent")}}
            for e in db.scalars(select(Employee).where(Employee.deleted_at.is_(None), Employee.status != "left").order_by(Employee.full_name))]


# Salaries and payroll --------------------------------------------------------------------------------------

@router.get("/salaries", tags=["Payroll"], dependencies=[require("payroll.read")])
def salaries(db: Db) -> list[dict[str, Any]]:
    structures = service.structure_on(db, date.max)
    lines: dict[uuid.UUID, list[Any]] = {}
    for line, component in db.execute(select(SalaryLine, SalaryComponent).join(SalaryComponent, SalaryComponent.id == SalaryLine.component_id)):
        lines.setdefault(line.structure_id, []).append((line, component))
    result = []
    for employee, title in db.execute(select(Employee, Designation.name).outerjoin(Designation, Designation.id == Employee.designation_id).where(Employee.deleted_at.is_(None), Employee.status != "left").order_by(Employee.full_name)):
        structure = structures.get(employee.id)
        rows = lines.get(structure.id, []) if structure else []
        parts = service.pay_lines(rows, 30, Decimal(0))
        gross = sum(p["amount_paise"] for p in parts if p["kind"] == "earning")
        result.append({"employee_id": employee.id, "name": employee.full_name, "employee_no": employee.employee_no, "designation": title, "effective_from": structure.effective_from if structure else None,
                       "gross_paise": gross, "net_paise": gross - sum(p["amount_paise"] for p in parts if p["kind"] == "deduction"),
                       "lines": [{"component_id": c.id, "name": c.name, "kind": c.kind, "method": c.method, "amount_paise": x.amount_paise, "percent": float(x.percent)} for x, c in rows]})
    return result


@router.post("/salaries/{employee_id}", tags=["Payroll"], status_code=201, dependencies=[require("payroll.process")])
def set_salary(employee_id: uuid.UUID, body: SalaryBody, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.set_salary(db, ctx, employee_id, body.effective_from, [r.model_dump() for r in body.lines], body.note))


@router.get("/payroll", tags=["Payroll"], dependencies=[require("payroll.read")])
def payroll_runs(db: Db, ctx: Member) -> list[dict[str, Any]]:
    counts = dict(db.execute(select(Payslip.run_id, func.count()).group_by(Payslip.run_id)).tuples().all())
    return [row_dict(r) | {"payslips": counts.get(r.id, 0), "own": r.processed_by == ctx.user_id} for r in db.scalars(select(PayrollRun).order_by(PayrollRun.month.desc()).limit(36))]


@router.post("/payroll", tags=["Payroll"], status_code=201, dependencies=[require("payroll.process")])
def run_payroll(body: Month, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.run_payroll(db, ctx, body.month))


@router.post("/payroll/{run_id}/action", tags=["Payroll"], dependencies=[require("payroll.approve", "payroll.process")])
def payroll_action(run_id: uuid.UUID, body: PayrollAction, db: Db, ctx: Member) -> dict[str, Any]:
    if body.action == "approve":
        ctx.need("payroll.approve")
    return row_dict(service.decide_payroll(db, ctx, run_id, body.action, body.paid_on))


def _slips(db: Session, *where: Any) -> list[dict[str, Any]]:
    lines: dict[uuid.UUID, list[dict[str, Any]]] = {}
    rows = db.execute(select(Payslip, Employee, PayrollRun, Designation.name).join(Employee, Employee.id == Payslip.employee_id).join(PayrollRun, PayrollRun.id == Payslip.run_id)
                      .outerjoin(Designation, Designation.id == Employee.designation_id).where(*where).order_by(PayrollRun.month.desc(), Employee.full_name)).all()
    for line in db.scalars(select(PayslipLine).where(PayslipLine.payslip_id.in_([s.id for s, *_ in rows])).order_by(PayslipLine.kind.desc(), PayslipLine.position)):
        lines.setdefault(line.payslip_id, []).append({"name": line.name, "kind": line.kind, "amount_paise": line.amount_paise})
    return [row_dict(s) | {"employee": e.full_name, "employee_no": e.employee_no, "designation": title, "bank": f"{e.bank_name} ••{e.bank_last4}" if e.bank_last4 else "", "month": r.month, "status": r.status, "lines": lines.get(s.id, [])}
            for s, e, r, title in rows]


@router.get("/payroll/{run_id}/payslips", tags=["Payroll"], dependencies=[require("payroll.read")])
def payslips(run_id: uuid.UUID, db: Db) -> list[dict[str, Any]]:
    return _slips(db, Payslip.run_id == run_id)


@router.get("/payroll/{run_id}/export", tags=["Payroll"], dependencies=[require("payroll.read")])
def export_payroll(run_id: uuid.UUID, db: Db, ctx: Member, format: Literal["xlsx", "csv"] = "xlsx") -> Response:
    rows = _slips(db, Payslip.run_id == run_id)
    if not rows:
        raise not_found("Payroll")
    names = list(dict.fromkeys(line["name"] for r in rows for line in r["lines"]))
    table = [[r["employee_no"], r["employee"], r["unpaid_days"], *(next((x["amount_paise"] / 100 for x in r["lines"] if x["name"] == n), 0) for n in names), r["gross_paise"] / 100, r["deduction_paise"] / 100, r["net_paise"] / 100] for r in rows]
    audit(db, ctx, "payroll.export", "payroll_runs", run_id, summary=f"Exported payroll for {rows[0]['month']:%B %Y}")
    return table_response(f"Payroll {rows[0]['month']:%b %Y}", ["Number", "Name", "Unpaid days", *names, "Gross (₹)", "Deductions (₹)", "Net (₹)"], table, format)


@router.get("/payslips/mine", tags=["Payroll"])
def my_payslips(db: Db, ctx: Member) -> list[dict[str, Any]]:
    return _slips(db, Payslip.employee_id == _me(db, ctx).id, PayrollRun.status == "paid")


@router.get("/payslips/{payslip_id}/pdf", tags=["Payroll"])
def payslip_pdf(payslip_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    rows = _slips(db, Payslip.id == payslip_id)
    if not rows or not (ctx.can("payroll.read") or (rows[0]["employee_id"] == str(ctx.employee_id) and rows[0]["status"] == "paid")):
        raise not_found("Payslip")
    return pdf_response(f"Payslip {rows[0]['employee']} {rows[0]['month']:%b %Y}", render_pdf("payslip.html", school=db.get_one(Tenant, ctx.tenant), slip=rows[0]))


def _component_rules(db: Session, ctx: Ctx, obj: SalaryComponent, values: dict[str, Any]) -> None:
    if obj.is_basic and (obj.kind != "earning" or obj.method != "fixed"):
        raise invalid("Basic pay must be a fixed earning.", is_basic="Not valid for this component.")


register(router, Resource("leave_types", LeaveType, "Leave type", "/leave-types", "academics.read", "hr.write", order="name", columns=("code", "name", "days_per_year", "is_paid", "is_active")))
register(router, Resource("salary_components", SalaryComponent, "Salary component", "/salary-components", "payroll.read", "payroll.process", order="position", before_save=_component_rules,
                          columns=("code", "name", "kind", "method", "is_basic", "is_active")))
register(router, Resource("salary_history", SalaryStructure, "Salary change", "/salary-history", "payroll.read", None, order="-effective_from", columns=("employee_id", "effective_from", "note")))
