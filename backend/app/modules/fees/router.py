import hashlib
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, page_body, read_upload, register, row_dict, with_labels
from app.core.db import Session, tenant_session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.export import pdf_response, render_pdf, table_response
from app.integrations import payments as gateway
from app.modules.academics.models import SchoolClass
from app.modules.academics.service import current_year, section_names, year_or_current
from app.modules.fees import service
from app.modules.fees.models import (
    BankLine,
    ConcessionType,
    Expense,
    ExpenseCategory,
    FeeHead,
    FeeInvoice,
    FeeInvoiceLine,
    FeeStructure,
    Payment,
    PaymentAllocation,
    PaymentOrder,
    Receipt,
    Refund,
    StudentConcession,
)
from app.modules.people.models import Enrolment, Student
from app.modules.tenancy.models import Tenant

router = APIRouter()
TAG = ["Fees"]
describe(FeeHead, lambda t: t.name, ("name", "code"))
describe(FeeStructure, lambda t: t.name, ("name",), "fees.read")
describe(ConcessionType, lambda t: t.name, ("name",), "fees.read")
describe(ExpenseCategory, lambda t: t.name, ("name",), "finance.read")

Paise = Annotated[int, Field(gt=0, le=1_000_000_000)]
Mode = Literal["cash", "upi", "card", "bank_transfer", "cheque", "demand_draft"]
Reason = Annotated[str, Field(min_length=5, max_length=300)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ItemBody(Body):
    head_id: uuid.UUID
    amount_paise: Paise


class InstalmentBody(Body):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    due_on: date
    items: Annotated[list[ItemBody], Field(min_length=1, max_length=30)]


class StructureBody(Body):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    class_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=40)]
    instalments: Annotated[list[InstalmentBody], Field(min_length=1, max_length=24)]


class Collect(Body):
    student_id: uuid.UUID
    amount_paise: Paise
    mode: Mode
    reference: Annotated[str, Field(max_length=80)] = ""
    received_on: date | None = None
    invoice_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    note: Annotated[str, Field(max_length=240)] = ""
    idempotency_key: Annotated[str, Field(min_length=8, max_length=80)]


class RefundBody(Body):
    amount_paise: Paise
    reason: Reason
    mode: Mode = "bank_transfer"


class Decision(Body):
    approve: bool
    reference: Annotated[str, Field(max_length=80)] = ""


class ReasonBody(Body):
    reason: Reason


class ConcessionBody(Body):
    student_id: uuid.UUID
    concession_type_id: uuid.UUID
    reason: Reason


class Remind(Body):
    student_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]


# Structures ------------------------------------------------------------------------------------------------

@router.get("/fees/structures", tags=TAG, dependencies=[require("fees.read")])
def structures(db: Db, year_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    year = year_or_current(db, year_id)
    return [service.structure_detail(db, s) for s in db.scalars(select(FeeStructure).where(FeeStructure.academic_year_id == year.id).order_by(FeeStructure.created_at))]


@router.post("/fees/structures", tags=TAG, status_code=201, dependencies=[require("fees.configure")])
def create_structure(body: StructureBody, db: Db, ctx: Member) -> dict[str, Any]:
    structure = FeeStructure(academic_year_id=current_year(db).id, name=body.name, class_ids=[])
    db.add(structure)
    db.flush()
    return service.structure_detail(db, service.save_structure(db, ctx, structure, body.model_dump()))


def _structure(db: Session, structure_id: uuid.UUID) -> FeeStructure:
    structure = db.scalars(select(FeeStructure).where(FeeStructure.id == structure_id).with_for_update()).first()
    if structure is None:
        raise not_found("Fee structure")
    return structure


@router.put("/fees/structures/{structure_id}", tags=TAG, dependencies=[require("fees.configure")])
def update_structure(structure_id: uuid.UUID, body: StructureBody, db: Db, ctx: Member) -> dict[str, Any]:
    return service.structure_detail(db, service.save_structure(db, ctx, _structure(db, structure_id), body.model_dump()))


@router.post("/fees/structures/{structure_id}/activate", tags=TAG, dependencies=[require("fees.configure")])
def activate(structure_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    structure = _structure(db, structure_id)
    clash = [s for s in db.scalars(select(FeeStructure).where(FeeStructure.academic_year_id == structure.academic_year_id, FeeStructure.status == "active", FeeStructure.id != structure.id))
             if set(s.class_ids) & set(structure.class_ids)]
    if clash:
        raise conflict(f"{clash[0].name} is already active for one of these classes. Archive it first.")
    structure.status = "active"
    audit(db, ctx, "fees.activate", "fee_structures", structure.id, summary=f"Activated {structure.name}")
    db.flush()
    return service.structure_detail(db, structure)


@router.post("/fees/structures/{structure_id}/archive", tags=TAG, dependencies=[require("fees.configure")])
def archive(structure_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    structure = _structure(db, structure_id)
    structure.status = "archived"
    audit(db, ctx, "fees.archive", "fee_structures", structure.id, summary=f"Archived {structure.name}")
    db.flush()
    return service.structure_detail(db, structure)


@router.post("/fees/structures/{structure_id}/issue", tags=TAG, dependencies=[require("fees.configure")])
def issue(structure_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, int]:
    return {"issued": service.issue_invoices(db, ctx, _structure(db, structure_id))}


# Students' accounts ----------------------------------------------------------------------------------------

@router.get("/fees/summary", tags=TAG, dependencies=[require("fees.read")])
def fee_summary(db: Db) -> dict[str, Any]:
    return service.summary(db, current_year(db))


@router.get("/fees/dues", tags=TAG, dependencies=[require("fees.read")])
def dues(db: Db, q: str = "", class_id: uuid.UUID | None = None, overdue: bool = True, page: Annotated[int, Query(ge=1)] = 1,
         page_size: Annotated[int, Query(ge=1, le=200)] = 25) -> dict[str, Any]:
    rows, total = _dues(db, q, class_id, overdue, page_size, (page - 1) * page_size)
    return page_body(rows, total, page, page_size)


def _dues(db: Session, q: str, class_id: uuid.UUID | None, overdue: bool, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
    year = current_year(db)
    owed = func.sum(FeeInvoice.total_paise - FeeInvoice.paid_paise)
    query = (select(Student.id, Student.full_name, Student.admission_no, Enrolment.section_id, owed.label("due_paise"), func.min(FeeInvoice.due_on).label("oldest"), func.count(FeeInvoice.id).label("invoices"))
             .join(FeeInvoice, FeeInvoice.student_id == Student.id).outerjoin(Enrolment, (Enrolment.student_id == Student.id) & (Enrolment.academic_year_id == year.id))
             .where(FeeInvoice.status.in_(service.OPEN)).group_by(Student.id, Student.full_name, Student.admission_no, Enrolment.section_id))
    if overdue:
        query = query.where(FeeInvoice.due_on < date.today())
    if class_id:
        query = query.where(Enrolment.class_id == class_id)
    if q.strip():
        query = query.where(or_(Student.full_name.ilike(f"%{q.strip()}%"), Student.admission_no.ilike(f"%{q.strip()}%")))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    names = section_names(db)
    return [dict(r._mapping) | {"due_paise": int(r.due_paise), "section": names.get(r.section_id), "days": max(0, (date.today() - r.oldest).days)}
            for r in db.execute(query.order_by(owed.desc()).limit(limit).offset(offset))], total


@router.get("/fees/dues/export", tags=TAG, dependencies=[require("fees.read")])
def export_dues(db: Db, ctx: Member, class_id: uuid.UUID | None = None, overdue: bool = True, format: Literal["xlsx", "csv"] = "xlsx") -> Response:
    rows, _ = _dues(db, "", class_id, overdue, 20_000, 0)
    audit(db, ctx, "fees.export", "fee_invoices", summary=f"Exported dues for {len(rows)} students")
    return table_response("Fee dues", ["Admission number", "Student", "Class", "Due (₹)", "Oldest due date", "Days overdue"],
                          [[r["admission_no"], r["full_name"], r["section"], r["due_paise"] / 100, r["oldest"], r["days"]] for r in rows], format)


@router.post("/fees/remind", tags=TAG, dependencies=[require("fees.collect")])
def remind(body: Remind, db: Db, ctx: Member) -> dict[str, int]:
    count = 0
    for student_id in set(body.student_ids):
        invoices = list(db.scalars(select(FeeInvoice).where(FeeInvoice.student_id == student_id, FeeInvoice.status.in_(service.OPEN)).order_by(FeeInvoice.due_on)))
        if invoices:
            count += service.send_reminder(db, student_id, [i for i in invoices if i.due_on <= date.today()] or invoices[:1], date.today())
    audit(db, ctx, "fees.remind", "fee_invoices", summary=f"Sent fee reminders for {len(set(body.student_ids))} students")
    return {"messages": count}


def _student(db: Session, student_id: uuid.UUID) -> Student:
    student = db.get(Student, student_id)
    if student is None or student.deleted_at:
        raise not_found("Student")
    return student


@router.get("/fees/students/{student_id}", tags=TAG, dependencies=[require("fees.read")])
def student_account(student_id: uuid.UUID, db: Db) -> dict[str, Any]:
    student = _student(db, student_id)
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id).order_by(Enrolment.started_on.desc())).first()
    concessions = [row_dict(c) | {"name": t.name, "method": t.method, "percent": t.percent, "type_amount_paise": t.amount_paise} for c, t in db.execute(
        select(StudentConcession, ConcessionType).join(ConcessionType, ConcessionType.id == StudentConcession.concession_type_id).where(StudentConcession.student_id == student_id))]
    return {"student": {"id": student.id, "name": student.full_name, "admission_no": student.admission_no, "status": student.status,
                        "section": section_names(db, [enrolment.section_id]).get(enrolment.section_id) if enrolment else None},
            "concessions": concessions, "ledger": service.ledger(db, student_id), **service.account(db, student_id)}


@router.post("/fees/collect", tags=TAG, status_code=201, dependencies=[require("fees.collect")])
def collect(body: Collect, db: Db, ctx: Member) -> dict[str, Any]:
    receipt = service.collect(db, ctx, student_id=body.student_id, amount=body.amount_paise, mode=body.mode, reference=body.reference, received_on=body.received_on,
                              invoice_ids=body.invoice_ids or None, idempotency_key=body.idempotency_key, note=body.note)
    return row_dict(receipt)


@router.post("/fees/invoices/{invoice_id}/cancel", tags=TAG, dependencies=[require("fees.approve")])
def cancel_invoice(invoice_id: uuid.UUID, body: ReasonBody, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.cancel_invoice(db, ctx, invoice_id, body.reason))


@router.post("/fees/payments/{payment_id}/refund", tags=TAG, status_code=201, dependencies=[require("fees.refund")])
def request_refund(payment_id: uuid.UUID, body: RefundBody, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.request_refund(db, ctx, payment_id, body.amount_paise, body.reason, body.mode))


@router.post("/fees/refunds/{refund_id}/decide", tags=TAG, dependencies=[require("fees.approve")])
def decide_refund(refund_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.decide_refund(db, ctx, refund_id, body.approve, body.reference))


@router.post("/fees/payments/{payment_id}/bounce", tags=TAG, dependencies=[require("fees.collect")])
def bounce(payment_id: uuid.UUID, body: ReasonBody, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.bounce(db, ctx, payment_id, body.reason))


@router.post("/fees/concessions", tags=TAG, status_code=201, dependencies=[require("fees.collect")])
def request_concession(body: ConcessionBody, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.communication.service import notify, users_with_permission

    student = _student(db, body.student_id)
    kind = db.get(ConcessionType, body.concession_type_id)
    if kind is None or not kind.is_active:
        raise invalid("Choose a concession from the list.", concession_type_id="Not available.")
    row = StudentConcession(academic_year_id=current_year(db).id, requested_by=ctx.user_id, **body.model_dump())
    db.add(row)
    db.flush()
    notify(db, users_with_permission(db, "fees.approve"), "approval", f"Concession to approve: {student.full_name}", f"{kind.name}. {body.reason}", "/app/fees/approvals")
    audit(db, ctx, "fees.concession_request", "student_concessions", row.id, summary=f"Asked for {kind.name} for {student.full_name}")
    return row_dict(row)


@router.post("/fees/concessions/{concession_id}/decide", tags=TAG, dependencies=[require("fees.approve")])
def decide_concession(concession_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.decide_concession(db, ctx, concession_id, body.approve))


@router.get("/fees/approvals", tags=TAG, dependencies=[require("fees.read")])
def approvals(db: Db, ctx: Member) -> dict[str, Any]:
    refunds = [row_dict(r) | {"student": name, "receipt": number, "own": r.requested_by == ctx.user_id} for r, name, number in db.execute(
        select(Refund, Student.full_name, Receipt.number).join(Student, Student.id == Refund.student_id).join(Receipt, Receipt.payment_id == Refund.payment_id)
        .where(Refund.status == "requested").order_by(Refund.created_at))]
    concessions = [row_dict(c) | {"student": name, "concession": t.name, "method": t.method, "percent": t.percent, "type_amount_paise": t.amount_paise, "own": c.requested_by == ctx.user_id}
                   for c, name, t in db.execute(select(StudentConcession, Student.full_name, ConcessionType).join(Student, Student.id == StudentConcession.student_id)
                                                .join(ConcessionType, ConcessionType.id == StudentConcession.concession_type_id).where(StudentConcession.status == "pending").order_by(StudentConcession.created_at))]
    return {"refunds": refunds, "concessions": concessions}


# Receipts and collection reports ---------------------------------------------------------------------------

@router.get("/fees/receipts", tags=TAG, dependencies=[require("fees.read")])
def receipts(db: Db, q: str = "", start: date | None = None, end: date | None = None, mode: str = "", page: Annotated[int, Query(ge=1)] = 1,
             page_size: Annotated[int, Query(ge=1, le=200)] = 25) -> dict[str, Any]:
    query = select(Receipt, Payment, Student.full_name, Student.admission_no).join(Payment, Payment.id == Receipt.payment_id).join(Student, Student.id == Receipt.student_id)
    if q.strip():
        needle = f"%{q.strip()}%"
        query = query.where(or_(Receipt.number.ilike(needle), Student.full_name.ilike(needle), Student.admission_no.ilike(needle), Payment.reference.ilike(needle)))
    if start:
        query = query.where(Payment.received_on >= start)
    if end:
        query = query.where(Payment.received_on <= end)
    if mode:
        query = query.where(Payment.mode == mode)
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(Receipt.id).subquery())) or 0
    rows = db.execute(query.order_by(Payment.received_on.desc(), Receipt.number.desc()).limit(page_size).offset((page - 1) * page_size))
    return page_body([{"id": r.id, "number": r.number, "payment_id": p.id, "student_id": p.student_id, "student": name, "admission_no": admission, "amount_paise": p.amount_paise,
                       "refunded_paise": p.refunded_paise, "mode": p.mode, "reference": p.reference, "received_on": p.received_on, "status": p.status, "is_simulated": p.is_simulated}
                      for r, p, name, admission in rows], total, page, page_size)


def receipt_pdf(db: Session, tenant_id: uuid.UUID, receipt: Receipt) -> Response:
    payment = db.get_one(Payment, receipt.payment_id)
    return pdf_response(f"Receipt {receipt.number}", render_pdf("receipt.html", school=db.get_one(Tenant, tenant_id), receipt=receipt, data=receipt.snapshot,
                                                                status=payment.status, refunded=payment.refunded_paise))


@router.get("/fees/receipts/{receipt_id}/pdf", tags=TAG, dependencies=[require("fees.read")])
def download_receipt(receipt_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    receipt = db.get(Receipt, receipt_id)
    if receipt is None:
        raise not_found("Receipt")
    return receipt_pdf(db, ctx.tenant, receipt)


@router.get("/fees/collection", tags=TAG, dependencies=[require("fees.read")])
def collection(db: Db, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    """Money received in a period by day, by method, by fee head and by class."""
    end = end or date.today()
    start = start or end - timedelta(days=29)
    if end < start or (end - start).days > 400:
        raise invalid("Choose a period of up to 400 days.", end="Outside the allowed range.")
    net = func.sum(Payment.amount_paise - Payment.refunded_paise)
    where = (Payment.status == "received", Payment.received_on.between(start, end))
    by_day = {d: int(a) for d, a in db.execute(select(Payment.received_on, net).where(*where).group_by(Payment.received_on))}
    by_mode = [{"mode": m, "amount_paise": int(a), "count": c} for m, a, c in db.execute(select(Payment.mode, net, func.count()).where(*where).group_by(Payment.mode).order_by(net.desc()))]
    # A payment is shared across an invoice's heads in proportion to what each head charges.
    share = func.sum(PaymentAllocation.amount_paise * (FeeInvoiceLine.amount_paise - FeeInvoiceLine.concession_paise) * 1.0 / func.nullif(FeeInvoice.total_paise, 0))
    by_head = [{"head": h, "amount_paise": round(a or 0)} for h, a in db.execute(select(FeeHead.name, share).join(FeeInvoiceLine, FeeInvoiceLine.head_id == FeeHead.id)
               .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id).join(PaymentAllocation, PaymentAllocation.invoice_id == FeeInvoice.id)
               .join(Payment, Payment.id == PaymentAllocation.payment_id).where(*where).group_by(FeeHead.name).order_by(share.desc().nulls_last()))]
    by_class = [{"class": c, "amount_paise": int(a)} for c, a in db.execute(select(SchoolClass.name, net).join(Enrolment, Enrolment.class_id == SchoolClass.id)
                .join(Payment, (Payment.student_id == Enrolment.student_id) & (Payment.academic_year_id == Enrolment.academic_year_id)).where(*where)
                .group_by(SchoolClass.id, SchoolClass.name, SchoolClass.level).order_by(SchoolClass.level))]
    days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    return {"start": start, "end": end, "total_paise": sum(by_day.values()), "by_day": [{"date": d, "amount_paise": by_day.get(d, 0)} for d in days], "by_mode": by_mode, "by_head": by_head, "by_class": by_class}


# Gateway callback ------------------------------------------------------------------------------------------

@router.post("/payments/webhook/{provider_name}", tags=["Payments"])
async def webhook(provider_name: str, request: Request) -> dict[str, str]:
    """Called by the payment provider. Trust comes only from the signature over the raw body."""
    from fastapi.concurrency import run_in_threadpool

    provider = gateway.provider()
    if provider_name != provider.name:
        raise not_found("Provider")
    event = provider.read_webhook(await request.body(), request.headers)
    await run_in_threadpool(handle_event, event, provider.name)
    return {"status": "ok"}


def handle_event(event: gateway.ProviderEvent, provider: str) -> None:
    from app.core.db import platform_session

    with platform_session() as db:
        tenant_id = db.scalar(select(PaymentOrder.tenant_id).where(PaymentOrder.provider_order_id == event.order_id))
    if tenant_id is None:
        raise not_found("Payment order")
    with tenant_session(tenant_id) as db:
        service.receive_event(db, event, provider)


# Expenses and reconciliation -------------------------------------------------------------------------------

@router.post("/expenses/{expense_id}/decide", tags=["Finance"], dependencies=[require("finance.approve")])
def decide_expense(expense_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    expense = db.scalars(select(Expense).where(Expense.id == expense_id).with_for_update()).first()
    if expense is None or expense.status != "pending":
        raise conflict("This expense has already been decided.")
    if expense.recorded_by == ctx.user_id:
        raise forbidden("Someone else must approve an expense you recorded.")
    expense.status, expense.approved_by = "approved" if body.approve else "rejected", ctx.user_id
    audit(db, ctx, "finance.expense", "expenses", expense.id, summary=f"Expense to {expense.payee} {expense.status}")
    db.flush()
    return with_labels(db, Expense, [row_dict(expense)])[0]


@router.get("/finance/summary", tags=["Finance"], dependencies=[require("finance.read")])
def finance_summary(db: Db, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    """Income received against approved expenses, month by month."""
    year = current_year(db)
    start, end = start or year.starts_on, min(end or date.today(), date.today())
    month = func.date_trunc("month", Payment.received_on)
    income = {m.date(): int(a) for m, a in db.execute(select(month, func.sum(Payment.amount_paise - Payment.refunded_paise)).where(
        Payment.status == "received", Payment.received_on.between(start, end)).group_by(month))}
    spent_month = func.date_trunc("month", Expense.spent_on)
    spent = {m.date(): int(a) for m, a in db.execute(select(spent_month, func.sum(Expense.amount_paise)).where(Expense.status == "approved", Expense.spent_on.between(start, end)).group_by(spent_month))}
    categories = [{"category": n, "amount_paise": int(a)} for n, a in db.execute(select(ExpenseCategory.name, func.sum(Expense.amount_paise)).join(Expense, Expense.category_id == ExpenseCategory.id)
                  .where(Expense.status == "approved", Expense.spent_on.between(start, end)).group_by(ExpenseCategory.name).order_by(func.sum(Expense.amount_paise).desc()))]
    months = sorted(set(income) | set(spent))
    return {"start": start, "end": end, "income_paise": sum(income.values()), "expense_paise": sum(spent.values()), "categories": categories,
            "months": [{"month": m, "income_paise": income.get(m, 0), "expense_paise": spent.get(m, 0)} for m in months],
            "pending_paise": int(db.scalar(select(func.coalesce(func.sum(Expense.amount_paise), 0)).where(Expense.status == "pending")) or 0)}


@router.get("/finance/reconciliation", tags=["Finance"], dependencies=[require("finance.read")])
def reconciliation(db: Db) -> dict[str, Any]:
    lines = [row_dict(line) | {"receipt": number, "student": name} for line, number, name in db.execute(
        select(BankLine, Receipt.number, Student.full_name).outerjoin(Receipt, Receipt.payment_id == BankLine.payment_id).outerjoin(Student, Student.id == Receipt.student_id)
        .order_by(BankLine.posted_on.desc()).limit(300))]
    matched = select(BankLine.payment_id).where(BankLine.payment_id.is_not(None))
    missing = [{"payment_id": p.id, "receipt": number, "student": name, "amount_paise": p.amount_paise, "mode": p.mode, "reference": p.reference, "received_on": p.received_on}
               for p, number, name in db.execute(select(Payment, Receipt.number, Student.full_name).join(Receipt, Receipt.payment_id == Payment.id).join(Student, Student.id == Payment.student_id)
               .where(Payment.status == "received", Payment.mode.not_in(("cash",)), Payment.is_simulated.is_(False), Payment.id.not_in(matched)).order_by(Payment.received_on.desc()).limit(200))]
    return {"lines": lines, "not_in_bank": missing}


@router.post("/finance/reconciliation/upload", tags=["Finance"], dependencies=[require("finance.write")])
def upload_statement(db: Db, ctx: Member, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    """Columns: Date, Description, Reference, Amount. Lines already uploaded are skipped."""
    added = skipped = matched = 0
    for number, raw in enumerate(read_upload(file), 2):
        row = {k.strip().lower(): v for k, v in raw.items()}
        try:
            posted = _day(row.get("date", ""))
            amount = int(Decimal(row.get("amount", "").replace(",", "").replace("₹", "")) * 100)
        except (ValueError, InvalidOperation) as exc:
            raise invalid(f"Row {number}: check the date and amount.", file="Needs Date, Description, Reference and Amount columns.") from exc
        if amount <= 0:
            continue
        reference, text = row.get("reference", "")[:80], row.get("description", "")[:300]
        fingerprint = hashlib.sha256(f"{posted}|{amount}|{reference}|{text}".encode()).hexdigest()
        if db.scalar(select(BankLine.id).where(BankLine.fingerprint == fingerprint)):
            skipped += 1
            continue
        line = BankLine(posted_on=posted, description=text, reference=reference, amount_paise=amount, fingerprint=fingerprint)
        used = select(BankLine.payment_id).where(BankLine.payment_id.is_not(None))
        if reference and (payment := db.scalars(select(Payment).where(Payment.reference == reference, Payment.amount_paise == amount, Payment.status == "received", Payment.id.not_in(used))).first()):
            line.payment_id, line.status = payment.id, "matched"
            matched += 1
        db.add(line)
        db.flush()
        added += 1
    audit(db, ctx, "finance.statement", "bank_lines", summary=f"Uploaded {added} bank lines, {matched} matched")
    return {"added": added, "skipped": skipped, "matched": matched}


def _day(raw: str) -> date:
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw.strip(), pattern).date()
        except ValueError:
            continue
    raise ValueError(raw)


class Match(Body):
    payment_id: uuid.UUID | None = None
    ignore: bool = False


@router.put("/finance/reconciliation/{line_id}", tags=["Finance"], dependencies=[require("finance.write")])
def match_line(line_id: uuid.UUID, body: Match, db: Db, ctx: Member) -> dict[str, Any]:
    line = db.scalars(select(BankLine).where(BankLine.id == line_id).with_for_update()).first()
    if line is None:
        raise not_found("Bank line")
    if body.payment_id:
        payment = db.get(Payment, body.payment_id)
        if payment is None or payment.amount_paise != line.amount_paise:
            raise invalid("The amounts are different.", payment_id="Choose a payment of the same amount.")
        if db.scalar(select(BankLine.id).where(BankLine.payment_id == body.payment_id, BankLine.id != line_id)):
            raise conflict("That payment is already matched to another bank line.")
    line.payment_id, line.status = body.payment_id, "matched" if body.payment_id else ("ignored" if body.ignore else "unmatched")
    audit(db, ctx, "finance.match", "bank_lines", line.id, summary=f"Bank line marked {line.status}")
    db.flush()
    return row_dict(line)


def _expense_rules(db: Session, ctx: Ctx, obj: Expense, values: dict[str, Any]) -> None:
    if obj.status not in (None, "pending"):
        raise conflict("An expense can't be changed once it is approved or rejected.")
    if obj.spent_on > date.today():
        raise invalid("The date can't be in the future.", spent_on="In the future.")
    obj.recorded_by = obj.recorded_by or ctx.user_id


def _expense_delete(db: Session, ctx: Ctx, obj: Expense) -> None:
    if obj.status == "approved":
        raise conflict("An approved expense can't be deleted.")


def _concession_type_rules(db: Session, ctx: Ctx, obj: ConcessionType, values: dict[str, Any]) -> None:
    if obj.method == "percent" and not 1 <= (obj.percent or 0) <= 100:
        raise invalid("Enter a percentage from 1 to 100.", percent="Must be 1 to 100.")
    if obj.method == "fixed" and (obj.amount_paise or 0) <= 0:
        raise invalid("Enter the amount per instalment.", amount_paise="Must be more than zero.")


register(router, Resource("fee_heads", FeeHead, "Fee head", "/fees/heads", "fees.read", "fees.configure", search=("name", "code"), order="name", filters=("category", "is_active"),
                          columns=("code", "name", "category", "is_refundable", "is_active")))
register(router, Resource("concession_types", ConcessionType, "Concession", "/fees/concession-types", "fees.read", "fees.configure", search=("name",), order="name", filters=("kind",),
                          before_save=_concession_type_rules, columns=("name", "kind", "method", "percent", "amount_paise", "is_active")))
register(router, Resource("expense_categories", ExpenseCategory, "Expense category", "/expense-categories", "finance.read", "finance.write", plural="Expense categories", search=("name",), order="name", columns=("name",)))
register(router, Resource("expenses", Expense, "Expense", "/expenses", "finance.read", "finance.write", search=("payee", "description", "reference"), order="-spent_on",
                          filters=("status", "mode"), readonly=("status", "recorded_by", "approved_by"), before_save=_expense_rules, before_delete=_expense_delete,
                          columns=("spent_on", "payee", "category_id", "amount_paise", "mode", "status")))
