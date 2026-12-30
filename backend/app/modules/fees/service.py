"""Fee accounting.

Every change to what a student owes goes through ``_post``, in the same transaction as the invoice or
payment it describes. For any student: ledger debits - credits = unpaid invoices - unused credit.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.export import rupees
from app.core.sequence import next_number, next_numbers
from app.integrations import payments as gateway
from app.modules.academics.models import AcademicYear
from app.modules.academics.service import current_year, section_names
from app.modules.communication.service import notify, notify_families, users_with_permission
from app.modules.fees.models import (
    ConcessionType,
    FeeHead,
    FeeInstalment,
    FeeInvoice,
    FeeInvoiceLine,
    FeeStructure,
    FeeStructureItem,
    LedgerEntry,
    Payment,
    PaymentAllocation,
    PaymentEvent,
    PaymentOrder,
    Receipt,
    Refund,
    StudentConcession,
)
from app.modules.people.models import Enrolment, Student

OPEN = ("open", "partial")


def _post(db: Session, ctx: Ctx | None, student_id: uuid.UUID, year_id: uuid.UUID, kind: str, description: str, source_id: uuid.UUID, *,
          debit: int = 0, credit: int = 0, on: date | None = None) -> None:
    if debit == credit == 0:
        return
    db.add(LedgerEntry(student_id=student_id, academic_year_id=year_id, kind=kind, debit_paise=debit, credit_paise=credit, entry_on=on or date.today(),
                       description=description[:200], source_id=source_id, created_by=ctx.user_id if ctx else None))


def _sum(db: Session, column: Any, *where: Any) -> int:
    """PostgreSQL adds bigints into a decimal. Money stays an int here."""
    return int(db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)) or 0)


def _settle(invoice: FeeInvoice) -> None:
    invoice.status = "paid" if invoice.paid_paise >= invoice.total_paise else ("partial" if invoice.paid_paise else "open")


# Structures ------------------------------------------------------------------------------------------------

def structure_detail(db: Session, structure: FeeStructure) -> dict[str, Any]:
    from app.core.crud import row_dict

    items: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for item, name in db.execute(select(FeeStructureItem, FeeHead.name).join(FeeHead, FeeHead.id == FeeStructureItem.head_id).join(
            FeeInstalment, FeeInstalment.id == FeeStructureItem.instalment_id).where(FeeInstalment.structure_id == structure.id).order_by(FeeHead.name)):
        items[item.instalment_id].append({"head_id": item.head_id, "head": name, "amount_paise": item.amount_paise})
    instalments = [{"id": i.id, "name": i.name, "due_on": i.due_on, "items": items[i.id], "total_paise": sum(x["amount_paise"] for x in items[i.id])}
                   for i in db.scalars(select(FeeInstalment).where(FeeInstalment.structure_id == structure.id).order_by(FeeInstalment.position))]
    issued = db.scalar(select(func.count(FeeInvoice.id)).join(FeeInstalment, FeeInstalment.id == FeeInvoice.instalment_id).where(
        FeeInstalment.structure_id == structure.id, FeeInvoice.status != "cancelled")) or 0
    return row_dict(structure) | {"instalments": instalments, "total_paise": sum(i["total_paise"] for i in instalments), "invoices": issued}


def save_structure(db: Session, ctx: Ctx, structure: FeeStructure, data: dict[str, Any]) -> FeeStructure:
    if structure_detail(db, structure)["invoices"]:
        raise conflict("Invoices have been issued from this structure, so its amounts are fixed. Copy it to make changes.")
    heads = set(db.scalars(select(FeeHead.id)))
    structure.name, structure.class_ids = data["name"], [str(c) for c in data["class_ids"]]
    for old in db.scalars(select(FeeInstalment).where(FeeInstalment.structure_id == structure.id)):
        db.delete(old)
    db.flush()
    for position, instalment in enumerate(data["instalments"]):
        row = FeeInstalment(structure_id=structure.id, name=instalment["name"], due_on=instalment["due_on"], position=position)
        db.add(row)
        db.flush()
        for item in instalment["items"]:
            if item["head_id"] not in heads:
                raise invalid("Choose fee heads from the list.", instalments="Unknown fee head.")
            db.add(FeeStructureItem(instalment_id=row.id, head_id=item["head_id"], amount_paise=item["amount_paise"]))
    db.flush()
    audit(db, ctx, "fees.structure", "fee_structures", structure.id, summary=f"Saved fee structure {structure.name}")
    return structure


# Concessions and invoices ----------------------------------------------------------------------------------

def _concessions(db: Session, student_ids: Iterable[uuid.UUID], year_id: uuid.UUID) -> dict[uuid.UUID, list[ConcessionType]]:
    found: dict[uuid.UUID, list[ConcessionType]] = defaultdict(list)
    for student_id, kind in db.execute(select(StudentConcession.student_id, ConcessionType).join(ConcessionType, ConcessionType.id == StudentConcession.concession_type_id)
                                       .where(StudentConcession.student_id.in_(set(student_ids)), StudentConcession.academic_year_id == year_id, StudentConcession.status == "approved")
                                       .order_by(StudentConcession.created_at)):
        found[student_id].append(kind)
    return found


def concession_on(lines: list[tuple[uuid.UUID, int]], concessions: list[ConcessionType]) -> list[int]:
    """Discount per line. Several concessions add up, but a line can never go below zero."""
    given = [0] * len(lines)
    for concession in concessions:
        eligible = [i for i, (head, _) in enumerate(lines) if not concession.head_ids or str(head) in concession.head_ids]
        if concession.method == "percent":
            for i in eligible:
                given[i] += lines[i][1] * concession.percent // 100
        else:
            left = concession.amount_paise
            for i in eligible:
                take = min(left, lines[i][1] - min(given[i], lines[i][1]))
                given[i] += take
                left -= take
        given = [min(g, amount) for g, (_, amount) in zip(given, lines, strict=True)]
    return given


def issue_invoices(db: Session, ctx: Ctx | None, structure: FeeStructure, student_ids: Iterable[uuid.UUID] | None = None,
                   instalment_ids: set[uuid.UUID] | None = None, on: date | None = None) -> int:
    """One invoice per student and instalment. Running it again only adds what is missing."""
    if structure.status != "active":
        raise conflict("Activate the fee structure before issuing invoices.")
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"invoices:{structure.id}"))))
    year = db.get_one(AcademicYear, structure.academic_year_id)
    query = select(Enrolment.student_id).join(Student, Student.id == Enrolment.student_id).where(
        Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled", Student.deleted_at.is_(None))
    if structure.class_ids:
        query = query.where(Enrolment.class_id.in_([uuid.UUID(c) for c in structure.class_ids]))
    if student_ids is not None:
        query = query.where(Enrolment.student_id.in_(set(student_ids)))
    students = list(db.scalars(query))
    instalments = [i for i in db.scalars(select(FeeInstalment).where(FeeInstalment.structure_id == structure.id).order_by(FeeInstalment.position))
                   if instalment_ids is None or i.id in instalment_ids]
    items: dict[uuid.UUID, list[tuple[uuid.UUID, int, str]]] = defaultdict(list)
    for instalment_id, head_id, amount, name in db.execute(select(FeeStructureItem.instalment_id, FeeStructureItem.head_id, FeeStructureItem.amount_paise, FeeHead.name)
                                                          .join(FeeHead, FeeHead.id == FeeStructureItem.head_id).where(FeeStructureItem.instalment_id.in_([i.id for i in instalments]))):
        items[instalment_id].append((head_id, amount, name))
    done = set(db.execute(select(FeeInvoice.student_id, FeeInvoice.instalment_id).where(
        FeeInvoice.instalment_id.in_([i.id for i in instalments]), FeeInvoice.status != "cancelled")).tuples().all())
    todo = [(s, i) for s in students for i in instalments if (s, i.id) not in done and items[i.id]]
    if not todo:
        return 0
    concessions = _concessions(db, students, year.id)
    lines: list[FeeInvoiceLine] = []
    for number, (student_id, instalment) in zip(next_numbers(db, "invoice", len(todo)), todo, strict=True):
        parts = items[instalment.id]
        discounts = concession_on([(h, a) for h, a, _ in parts], concessions[student_id])
        gross, off = sum(a for _, a, _ in parts), sum(discounts)
        invoice = FeeInvoice(number=number, academic_year_id=year.id, student_id=student_id, instalment_id=instalment.id, title=instalment.name, issued_on=on or date.today(),
                             due_on=instalment.due_on, gross_paise=gross, concession_paise=off, total_paise=gross - off, paid_paise=0, late_fee_paise=0)
        _settle(invoice)
        db.add(invoice)
        lines += [FeeInvoiceLine(invoice_id=invoice.id, head_id=h, description=n, amount_paise=a, concession_paise=d) for (h, a, n), d in zip(parts, discounts, strict=True)]
        _post(db, ctx, student_id, year.id, "invoice", f"{instalment.name}, {number}", invoice.id, debit=gross - off, on=on)
    db.flush()
    db.add_all(lines)
    db.flush()
    audit(db, ctx, "fees.issue", "fee_structures", structure.id, summary=f"Issued {len(todo)} invoices from {structure.name}")
    return len(todo)


def issue_for_new_student(db: Session, ctx: Ctx, student: Student) -> int:
    """The instalment running when the student joins, and every later one."""
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student.id, Enrolment.status == "enrolled")).first()
    if enrolment is None:
        return 0
    count = 0
    for structure in db.scalars(select(FeeStructure).where(FeeStructure.academic_year_id == enrolment.academic_year_id, FeeStructure.status == "active")):
        if structure.class_ids and str(enrolment.class_id) not in structure.class_ids:
            continue
        instalments = list(db.scalars(select(FeeInstalment).where(FeeInstalment.structure_id == structure.id).order_by(FeeInstalment.due_on)))
        past = [i for i in instalments if i.due_on < student.admitted_on]
        wanted = {i.id for i in instalments if i.due_on >= student.admitted_on} | ({past[-1].id} if past else set())
        count += issue_invoices(db, ctx, structure, [student.id], wanted)
    return count


def charge(db: Session, ctx: Ctx | None, student_id: uuid.UUID, head: FeeHead, title: str, amount: int, due_on: date, on: date | None = None) -> FeeInvoice | None:
    """A one-off invoice, such as a month's transport. The title makes it idempotent."""
    year = current_year(db)
    if db.scalar(select(FeeInvoice.id).where(FeeInvoice.student_id == student_id, FeeInvoice.academic_year_id == year.id, FeeInvoice.title == title, FeeInvoice.status != "cancelled")):
        return None
    parts = [(head.id, amount)]
    off = sum(concession_on(parts, _concessions(db, [student_id], year.id)[student_id]))
    invoice = FeeInvoice(number=next_number(db, "invoice"), academic_year_id=year.id, student_id=student_id, title=title, issued_on=on or date.today(), due_on=due_on,
                         gross_paise=amount, concession_paise=off, total_paise=amount - off, paid_paise=0, late_fee_paise=0)
    _settle(invoice)
    db.add(invoice)
    db.flush()
    db.add(FeeInvoiceLine(invoice_id=invoice.id, head_id=head.id, description=head.name, amount_paise=amount, concession_paise=off))
    _post(db, ctx, student_id, year.id, "invoice", f"{title}, {invoice.number}", invoice.id, debit=amount - off, on=on)
    db.flush()
    return invoice


def head_for(db: Session, category: str, name: str) -> FeeHead:
    head = db.scalars(select(FeeHead).where(FeeHead.category == category, FeeHead.is_active).order_by(FeeHead.created_at)).first()
    if head is None:
        head = FeeHead(code=category.upper()[:20], name=name, category=category)
        db.add(head)
        db.flush()
    return head


def decide_concession(db: Session, ctx: Ctx, concession_id: uuid.UUID, approve: bool) -> StudentConcession:
    row = db.scalars(select(StudentConcession).where(StudentConcession.id == concession_id).with_for_update()).first()
    if row is None or row.status != "pending":
        raise conflict("This concession has already been decided.")
    if row.requested_by == ctx.user_id:
        raise forbidden("Someone else must approve a concession you asked for.")
    row.status, row.decided_by, row.decided_at = "approved" if approve else "rejected", ctx.user_id, datetime.now(UTC)
    db.flush()
    saved = _reprice(db, ctx, row.student_id, row.academic_year_id) if approve else 0
    student = db.get_one(Student, row.student_id)
    audit(db, ctx, "fees.concession", "student_concessions", row.id, summary=f"Concession {row.status} for {student.full_name}" + (f", {rupees(saved)} off open invoices" if saved else ""))
    notify(db, [row.requested_by], "general", f"Concession {row.status}: {student.full_name}", "", f"/app/fees/students/{student.id}")
    return row


def _reprice(db: Session, ctx: Ctx, student_id: uuid.UUID, year_id: uuid.UUID) -> int:
    """Applies approved concessions to invoices that are still unpaid. Never below what is already paid."""
    concessions, saved = _concessions(db, [student_id], year_id)[student_id], 0
    for invoice in db.scalars(select(FeeInvoice).where(FeeInvoice.student_id == student_id, FeeInvoice.academic_year_id == year_id, FeeInvoice.status.in_(OPEN)).with_for_update()):
        lines = [line for line in db.scalars(select(FeeInvoiceLine).where(FeeInvoiceLine.invoice_id == invoice.id).order_by(FeeInvoiceLine.id))]
        late = set(db.scalars(select(FeeHead.id).where(FeeHead.category == "late_fee")))
        priced = [line for line in lines if line.head_id not in late]
        discounts = concession_on([(line.head_id, line.amount_paise) for line in priced], concessions)
        room = invoice.total_paise - invoice.paid_paise
        extra = min(sum(discounts) - invoice.concession_paise, room)
        if extra <= 0:
            continue
        left = invoice.concession_paise + extra
        for line, discount in zip(priced, discounts, strict=True):
            line.concession_paise = min(discount, left)
            left -= line.concession_paise
        invoice.concession_paise += extra
        invoice.total_paise -= extra
        _settle(invoice)
        _post(db, ctx, student_id, year_id, "adjustment", f"Concession on {invoice.number}", invoice.id, credit=extra)
        saved += extra
    db.flush()
    return saved


def cancel_invoice(db: Session, ctx: Ctx, invoice_id: uuid.UUID, reason: str) -> FeeInvoice:
    invoice = db.scalars(select(FeeInvoice).where(FeeInvoice.id == invoice_id).with_for_update()).first()
    if invoice is None:
        raise not_found("Invoice")
    if invoice.status == "cancelled":
        raise conflict("This invoice is already cancelled.")
    if invoice.paid_paise:
        raise conflict("Money has been received against this invoice. Refund it first.")
    _post(db, ctx, invoice.student_id, invoice.academic_year_id, "cancellation", f"Cancelled {invoice.number}: {reason}", invoice.id, credit=invoice.total_paise)
    invoice.status, invoice.cancel_reason = "cancelled", reason
    audit(db, ctx, "fees.cancel", "fee_invoices", invoice.id, summary=f"Cancelled {invoice.number}", changes={"reason": [None, reason]})
    return invoice


# Payments --------------------------------------------------------------------------------------------------

def collect(db: Session, ctx: Ctx | None, *, student_id: uuid.UUID, amount: int, mode: str, reference: str = "", received_on: date | None = None,
            invoice_ids: list[uuid.UUID] | None = None, idempotency_key: str | None = None, note: str = "", order: PaymentOrder | None = None) -> Receipt:
    """Record money received, settle invoices oldest first, and issue the receipt."""
    student = db.scalars(select(Student).where(Student.id == student_id).with_for_update()).first()
    if student is None:
        raise not_found("Student")
    if idempotency_key:
        # The same form submitted twice, or a retry after a dropped connection, returns the first receipt.
        earlier = db.scalars(select(Payment).where(Payment.idempotency_key == idempotency_key)).first()
        if earlier:
            return db.scalars(select(Receipt).where(Receipt.payment_id == earlier.id)).one()
    received_on = received_on or date.today()
    if amount <= 0:
        raise invalid("Enter an amount.", amount_paise="Must be more than zero.")
    if received_on > date.today():
        raise invalid("The payment date can't be in the future.", received_on="In the future.")
    if mode not in ("cash", "online") and not reference:
        raise invalid("Enter the transaction or cheque number.", reference="This is required.")
    query = select(FeeInvoice).where(FeeInvoice.student_id == student_id, FeeInvoice.status.in_(OPEN)).order_by(FeeInvoice.due_on, FeeInvoice.number)
    if invoice_ids:
        query = query.where(FeeInvoice.id.in_(invoice_ids))
    invoices = list(db.scalars(query.with_for_update()))
    due = sum(i.total_paise - i.paid_paise for i in invoices)
    if amount > due and order is None:
        raise invalid(f"Only {rupees(due)} is due. Enter that amount or less.", amount_paise="More than the amount due.")
    year_id = invoices[0].academic_year_id if invoices else current_year(db).id
    payment = Payment(student_id=student_id, academic_year_id=year_id, amount_paise=amount, mode=mode, reference=reference, received_on=received_on, note=note,
                      received_by=ctx.user_id if ctx else None, order_id=order.id if order else None, is_simulated=bool(order and order.is_simulated), idempotency_key=idempotency_key)
    db.add(payment)
    db.flush()
    left, settled = amount, []
    for invoice in invoices:
        part = min(left, invoice.total_paise - invoice.paid_paise)
        if part <= 0:
            break
        invoice.paid_paise += part
        _settle(invoice)
        db.add(PaymentAllocation(payment_id=payment.id, invoice_id=invoice.id, amount_paise=part))
        settled.append({"invoice": invoice.number, "title": invoice.title, "amount_paise": part, "balance_paise": invoice.total_paise - invoice.paid_paise})
        left -= part
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id).order_by(Enrolment.started_on.desc())).first()
    receipt = Receipt(number=next_number(db, "receipt"), payment_id=payment.id, student_id=student_id, snapshot={
        "student": student.full_name, "admission_no": student.admission_no, "section": section_names(db, [enrolment.section_id]).get(enrolment.section_id, "") if enrolment else "",
        "amount_paise": amount, "mode": mode, "reference": reference, "received_on": received_on.isoformat(), "received_by": ctx.name if ctx else "Online payment",
        "lines": settled, "credit_paise": left, "is_simulated": payment.is_simulated, "note": note})
    db.add(receipt)
    _post(db, ctx, student_id, year_id, "payment", f"Receipt {receipt.number}, {mode.replace('_', ' ')}", payment.id, credit=amount, on=received_on)
    db.flush()
    audit(db, ctx, "fees.collect", "payments", payment.id, summary=f"Received {rupees(amount)} from {student.full_name}, receipt {receipt.number}")
    notify_families(db, [student_id], "payment_receipt", f"Payment received: {rupees(amount)}", f"Receipt {receipt.number} for {{student}}.", "/family/fees")
    return receipt


def _unwind(db: Session, payment: Payment, amount: int) -> None:
    """Takes an amount back off the invoices a payment settled, newest first, so they show as due again."""
    unallocated = payment.amount_paise - payment.refunded_paise - _sum(db, PaymentAllocation.amount_paise, PaymentAllocation.payment_id == payment.id)
    left = amount - min(amount, max(0, unallocated))
    allocations = db.execute(select(PaymentAllocation, FeeInvoice).join(FeeInvoice, FeeInvoice.id == PaymentAllocation.invoice_id).where(PaymentAllocation.payment_id == payment.id)
                             .order_by(FeeInvoice.due_on.desc(), FeeInvoice.number.desc()).with_for_update()).all()
    for allocation, invoice in allocations:
        part = min(left, allocation.amount_paise)
        if part <= 0:
            continue
        allocation.amount_paise -= part
        invoice.paid_paise -= part
        _settle(invoice)
        left -= part


def request_refund(db: Session, ctx: Ctx, payment_id: uuid.UUID, amount: int, reason: str, mode: str) -> Refund:
    payment = db.scalars(select(Payment).where(Payment.id == payment_id).with_for_update()).first()
    if payment is None or payment.status != "received":
        raise not_found("Payment")
    waiting = _sum(db, Refund.amount_paise, Refund.payment_id == payment_id, Refund.status == "requested")
    available = payment.amount_paise - payment.refunded_paise - waiting
    if not 0 < amount <= available:
        raise invalid(f"At most {rupees(available)} of this payment can be refunded.", amount_paise="Outside the allowed range.")
    refund = Refund(number=next_number(db, "refund"), payment_id=payment_id, student_id=payment.student_id, amount_paise=amount, reason=reason, mode=mode, requested_by=ctx.user_id)
    db.add(refund)
    db.flush()
    audit(db, ctx, "fees.refund_request", "refunds", refund.id, summary=f"Asked for a refund of {rupees(amount)}, {refund.number}")
    notify(db, users_with_permission(db, "fees.approve"), "approval", f"Refund to approve: {rupees(amount)}", reason, "/app/fees/approvals")
    return refund


def decide_refund(db: Session, ctx: Ctx, refund_id: uuid.UUID, approve: bool, reference: str) -> Refund:
    refund = db.scalars(select(Refund).where(Refund.id == refund_id).with_for_update()).first()
    if refund is None or refund.status != "requested":
        raise conflict("This refund has already been decided.")
    if refund.requested_by == ctx.user_id:
        raise forbidden("Someone else must approve a refund you asked for.")
    refund.status, refund.decided_by, refund.decided_at, refund.reference = "approved" if approve else "rejected", ctx.user_id, datetime.now(UTC), reference
    if approve:
        payment = db.scalars(select(Payment).where(Payment.id == refund.payment_id).with_for_update()).one()
        _unwind(db, payment, refund.amount_paise)
        payment.refunded_paise += refund.amount_paise
        _post(db, ctx, refund.student_id, payment.academic_year_id, "refund", f"Refund {refund.number}: {refund.reason}", refund.id, debit=refund.amount_paise)
    db.flush()
    audit(db, ctx, "fees.refund", "refunds", refund.id, summary=f"Refund {refund.number} {refund.status}, {rupees(refund.amount_paise)}")
    notify(db, [refund.requested_by], "general", f"Refund {refund.status}: {refund.number}", "", f"/app/fees/students/{refund.student_id}")
    return refund


def bounce(db: Session, ctx: Ctx, payment_id: uuid.UUID, reason: str) -> Payment:
    """A cheque or transfer that failed after the receipt was issued."""
    payment = db.scalars(select(Payment).where(Payment.id == payment_id).with_for_update()).first()
    if payment is None or payment.status != "received":
        raise conflict("This payment is not active.")
    if payment.mode not in ("cheque", "demand_draft", "bank_transfer") or payment.refunded_paise:
        raise conflict("Only a cheque, draft or bank transfer without refunds can be marked as bounced.")
    _unwind(db, payment, payment.amount_paise)
    payment.status, payment.note = "bounced", f"{payment.note} Bounced: {reason}".strip()[:240]
    _post(db, ctx, payment.student_id, payment.academic_year_id, "bounce", f"Payment bounced: {reason}", payment.id, debit=payment.amount_paise)
    db.flush()
    audit(db, ctx, "fees.bounce", "payments", payment.id, summary=f"Payment of {rupees(payment.amount_paise)} bounced")
    notify_families(db, [payment.student_id], "fee_reminder", "A fee payment did not go through", f"{rupees(payment.amount_paise)} for {{student}} is due again. {reason}", "/family/fees")
    return payment


# Online payments -------------------------------------------------------------------------------------------

def start_order(db: Session, user_id: uuid.UUID, student: Student, invoice_ids: list[uuid.UUID]) -> PaymentOrder:
    invoices = list(db.scalars(select(FeeInvoice).where(FeeInvoice.id.in_(invoice_ids), FeeInvoice.student_id == student.id, FeeInvoice.status.in_(OPEN))))
    if len(invoices) != len(set(invoice_ids)):
        raise conflict("One of these invoices has already been paid or changed. Reload the page.")
    amount, provider = sum(i.total_paise - i.paid_paise for i in invoices), gateway.provider()
    order = PaymentOrder(provider=provider.name, provider_order_id=provider.create_order(amount, invoices[0].number), student_id=student.id, invoice_ids=[str(i.id) for i in invoices],
                         amount_paise=amount, is_simulated=provider.simulated, created_by=user_id)
    db.add(order)
    db.flush()
    return order


def receive_event(db: Session, event: gateway.ProviderEvent, provider: str) -> Receipt | None:
    """Handles a verified provider callback exactly once."""
    order = db.scalars(select(PaymentOrder).where(PaymentOrder.provider_order_id == event.order_id).with_for_update()).first()
    if order is None:
        raise not_found("Payment order")
    if db.scalar(select(PaymentEvent.id).where(PaymentEvent.provider == provider, PaymentEvent.event_id == event.event_id)):
        return None
    db.add(PaymentEvent(provider=provider, event_id=event.event_id, order_id=order.id, kind=event.kind, payload=event.payload))
    db.flush()
    if event.kind != "paid":
        if order.status == "created":
            order.status = "failed"
        return None
    if order.status == "paid":
        return None
    if event.amount_paise != order.amount_paise:
        raise conflict("The amount paid does not match the order. The payment needs manual review.")
    order.status = "paid"
    return collect(db, None, student_id=order.student_id, amount=order.amount_paise, mode="online", reference=event.payment_ref,
                   invoice_ids=[uuid.UUID(i) for i in order.invoice_ids], order=order)


def expire_orders(db: Session) -> None:
    for order in db.scalars(select(PaymentOrder).where(PaymentOrder.status == "created", PaymentOrder.created_at < datetime.now(UTC) - timedelta(hours=24)).with_for_update(skip_locked=True)):
        order.status = "expired"


# Nightly ---------------------------------------------------------------------------------------------------

def late_fee_for(rule: dict[str, Any], base: int, days_overdue: int) -> int:
    late = days_overdue - rule["grace_days"]
    if not rule["enabled"] or late <= 0:
        return 0
    if rule["method"] == "fixed":
        return int(rule["amount_paise"])
    if rule["method"] == "percent":
        amount = base * rule["percent"] // 100
    else:
        amount = rule["amount_paise"] * late
    return int(min(amount, rule["cap_paise"]) if rule["cap_paise"] else amount)


def apply_late_fees(db: Session, today: date) -> int:
    """Tops each overdue invoice up to the late fee it should carry today, so a repeat run adds nothing."""
    from app.modules.tenancy.router import school_settings

    rule = school_settings(db)["late_fee"]
    if not rule["enabled"]:
        return 0
    head, count = head_for(db, "late_fee", "Late fee"), 0
    for invoice in db.scalars(select(FeeInvoice).where(FeeInvoice.status.in_(OPEN), FeeInvoice.due_on < today).with_for_update()):
        extra = late_fee_for(rule, invoice.gross_paise - invoice.concession_paise, (today - invoice.due_on).days) - invoice.late_fee_paise
        if extra <= 0:
            continue
        line = db.scalars(select(FeeInvoiceLine).where(FeeInvoiceLine.invoice_id == invoice.id, FeeInvoiceLine.head_id == head.id)).first()
        if line is None:
            line = FeeInvoiceLine(invoice_id=invoice.id, head_id=head.id, description=head.name, amount_paise=0, concession_paise=0)
            db.add(line)
        line.amount_paise += extra
        invoice.late_fee_paise += extra
        invoice.total_paise += extra
        _post(db, None, invoice.student_id, invoice.academic_year_id, "late_fee", f"Late fee on {invoice.number}", invoice.id, debit=extra, on=today)
        count += 1
    db.flush()
    return count


def remind_dues(db: Session, today: date) -> int:
    from app.modules.tenancy.router import school_settings

    dates = [today - timedelta(days=d) for d in school_settings(db)["fee_reminder_days"]]
    due: dict[uuid.UUID, list[FeeInvoice]] = defaultdict(list)
    for invoice in db.scalars(select(FeeInvoice).where(FeeInvoice.status.in_(OPEN), FeeInvoice.due_on.in_(dates))):
        due[invoice.student_id].append(invoice)
    return sum(send_reminder(db, student_id, invoices, today) for student_id, invoices in due.items())


def send_reminder(db: Session, student_id: uuid.UUID, invoices: list[FeeInvoice], today: date) -> int:
    amount = sum(i.total_paise - i.paid_paise for i in invoices)
    first = min(i.due_on for i in invoices)
    when = f"was due on {first:%d %B}" if first < today else ("is due today" if first == today else f"is due on {first:%d %B}")
    return notify_families(db, [student_id], "fee_reminder", f"Fees for {{student}}: {rupees(amount)}", f"{rupees(amount)} for {', '.join(i.title for i in invoices)} {when}.", "/family/fees")


# Reading ---------------------------------------------------------------------------------------------------

def balance(db: Session, student_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.debit_paise - LedgerEntry.credit_paise), 0)).where(LedgerEntry.student_id == student_id)) or 0)


def account(db: Session, student_id: uuid.UUID, year_id: uuid.UUID | None = None) -> dict[str, Any]:
    from app.core.crud import row_dict

    where = [FeeInvoice.student_id == student_id]
    if year_id:
        where.append(FeeInvoice.academic_year_id == year_id)
    invoices = list(db.scalars(select(FeeInvoice).where(*where).order_by(FeeInvoice.due_on, FeeInvoice.number)))
    lines: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for line in db.scalars(select(FeeInvoiceLine).where(FeeInvoiceLine.invoice_id.in_([i.id for i in invoices])).order_by(FeeInvoiceLine.created_at)):
        lines[line.invoice_id].append({"description": line.description, "amount_paise": line.amount_paise, "concession_paise": line.concession_paise})
    payments = [row_dict(p) | {"receipt": number, "receipt_id": receipt_id} for p, number, receipt_id in db.execute(
        select(Payment, Receipt.number, Receipt.id).join(Receipt, Receipt.payment_id == Payment.id).where(Payment.student_id == student_id).order_by(Payment.received_on.desc(), Payment.created_at.desc()))]
    today = date.today()
    live = [i for i in invoices if i.status in OPEN]
    return {
        "balance_paise": balance(db, student_id), "due_paise": sum(i.total_paise - i.paid_paise for i in live),
        "overdue_paise": sum(i.total_paise - i.paid_paise for i in live if i.due_on < today),
        "invoices": [row_dict(i) | {"balance_paise": i.total_paise - i.paid_paise if i.status != "cancelled" else 0, "is_overdue": i.status in OPEN and i.due_on < today, "lines": lines[i.id]} for i in invoices],
        "payments": payments,
        "refunds": [row_dict(r) for r in db.scalars(select(Refund).where(Refund.student_id == student_id).order_by(Refund.created_at.desc()))],
    }


def ledger(db: Session, student_id: uuid.UUID) -> list[dict[str, Any]]:
    from app.core.crud import row_dict

    running, rows = 0, []
    for entry in db.scalars(select(LedgerEntry).where(LedgerEntry.student_id == student_id).order_by(LedgerEntry.created_at, LedgerEntry.id)):
        running += entry.debit_paise - entry.credit_paise
        rows.append(row_dict(entry) | {"balance_paise": running})
    return rows


def summary(db: Session, year: AcademicYear) -> dict[str, Any]:
    billed, paid, late, off = db.execute(select(*(func.coalesce(func.sum(c), 0) for c in (FeeInvoice.total_paise, FeeInvoice.paid_paise, FeeInvoice.late_fee_paise, FeeInvoice.concession_paise)))
                                         .where(FeeInvoice.academic_year_id == year.id, FeeInvoice.status != "cancelled")).one()
    today = date.today()
    overdue, defaulters = db.execute(select(func.coalesce(func.sum(FeeInvoice.total_paise - FeeInvoice.paid_paise), 0), func.count(func.distinct(FeeInvoice.student_id)))
                                     .where(FeeInvoice.academic_year_id == year.id, FeeInvoice.status.in_(OPEN), FeeInvoice.due_on < today)).one()
    received = select(func.coalesce(func.sum(Payment.amount_paise - Payment.refunded_paise), 0)).where(Payment.status == "received")
    return {"billed_paise": int(billed), "collected_paise": int(paid), "outstanding_paise": int(billed) - int(paid), "overdue_paise": int(overdue), "overdue_students": defaulters,
            "late_fee_paise": int(late), "concession_paise": int(off), "today_paise": int(db.scalar(received.where(Payment.received_on == today)) or 0),
            "month_paise": int(db.scalar(received.where(Payment.received_on >= today.replace(day=1))) or 0)}
