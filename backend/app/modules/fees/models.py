"""Fee tables. Amounts are whole paise.

The ledger is append-only and is the record of truth for a student's balance. Invoices carry running
totals for speed; a test checks that the two always agree.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Date, Index, Integer, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, json_col, moment, money, string

MODES = ("cash", "upi", "card", "bank_transfer", "cheque", "demand_draft", "online")


class FeeHead(TenantEntity):
    __tablename__ = "fee_heads"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    code: Mapped[str] = string(20)
    name: Mapped[str] = string(80)
    category: Mapped[str] = choice("tuition", "admission", "examination", "transport", "hostel", "laboratory",
                                   "activity", "late_fee", "other", default="other")
    is_refundable: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class FeeStructure(TenantEntity):
    __tablename__ = "fee_structures"
    __table_args__ = (UniqueConstraint("academic_year_id", "name"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    name: Mapped[str] = string(120)
    class_ids: Mapped[list[str]] = json_col(list)
    status: Mapped[str] = choice("draft", "active", "archived", default="draft")


class FeeInstalment(TenantEntity):
    __tablename__ = "fee_instalments"
    __table_args__ = (UniqueConstraint("structure_id", "name"),)

    structure_id: Mapped[uuid.UUID] = fk("fee_structures", ondelete="CASCADE")
    name: Mapped[str] = string(60)
    due_on: Mapped[date] = mapped_column(Date)
    position: Mapped[int] = mapped_column(Integer, default=0)


class FeeStructureItem(TenantEntity):
    __tablename__ = "fee_structure_items"
    __table_args__ = (UniqueConstraint("instalment_id", "head_id"),)

    instalment_id: Mapped[uuid.UUID] = fk("fee_instalments", ondelete="CASCADE")
    head_id: Mapped[uuid.UUID] = fk("fee_heads")
    amount_paise: Mapped[int] = money()


class ConcessionType(TenantEntity):
    __tablename__ = "concession_types"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)
    kind: Mapped[str] = choice("discount", "scholarship", "rte", "staff_child", "sibling", default="discount")
    method: Mapped[str] = choice("percent", "fixed", default="percent")
    percent: Mapped[int] = mapped_column(Integer, default=0)
    amount_paise: Mapped[int] = money(label="Fixed amount per instalment")
    head_ids: Mapped[list[str]] = json_col(list)  # empty: every head except late fees
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class StudentConcession(TenantEntity):
    __tablename__ = "student_concessions"
    __table_args__ = (UniqueConstraint("academic_year_id", "student_id", "concession_type_id"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    concession_type_id: Mapped[uuid.UUID] = fk("concession_types")
    reason: Mapped[str] = string(300, default="")
    status: Mapped[str] = choice("pending", "approved", "rejected", default="pending", index=True)
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_at: Mapped[datetime | None] = moment()


class FeeInvoice(TenantEntity):
    __tablename__ = "fee_invoices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "number"),
        Index("uq_fee_invoices_instalment", "student_id", "instalment_id", unique=True,
              postgresql_where=text("instalment_id IS NOT NULL AND status <> 'cancelled'")),
        Index("ix_fee_invoices_due", "tenant_id", "status", "due_on"),
        CheckConstraint("paid_paise >= 0 AND paid_paise <= total_paise", name="paid_within_total"),
    )

    number: Mapped[str] = string(30)
    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    student_id: Mapped[uuid.UUID] = fk("students")
    instalment_id: Mapped[uuid.UUID | None] = fk("fee_instalments", null=True, ondelete="RESTRICT")
    title: Mapped[str] = string(120)
    issued_on: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date)
    gross_paise: Mapped[int] = money()
    concession_paise: Mapped[int] = money()
    late_fee_paise: Mapped[int] = money()
    total_paise: Mapped[int] = money()
    paid_paise: Mapped[int] = money()
    status: Mapped[str] = choice("open", "partial", "paid", "cancelled", default="open")
    cancel_reason: Mapped[str] = string(240, default="")


class FeeInvoiceLine(TenantEntity):
    __tablename__ = "fee_invoice_lines"

    invoice_id: Mapped[uuid.UUID] = fk("fee_invoices", ondelete="CASCADE")
    head_id: Mapped[uuid.UUID] = fk("fee_heads")
    description: Mapped[str] = string(120)
    amount_paise: Mapped[int] = money()
    concession_paise: Mapped[int] = money()


class PaymentOrder(TenantEntity):
    """An online payment attempt. It only becomes a payment after the provider's signature is verified."""

    __tablename__ = "payment_orders"

    provider: Mapped[str] = string(30)
    provider_order_id: Mapped[str] = string(80, unique=True)
    student_id: Mapped[uuid.UUID] = fk("students")
    invoice_ids: Mapped[list[str]] = json_col(list)
    amount_paise: Mapped[int] = money()
    status: Mapped[str] = choice("created", "paid", "failed", "expired", default="created", index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class PaymentEvent(TenantEntity):
    """Provider callbacks, stored once each so a repeated webhook cannot credit a student twice."""

    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"),)

    provider: Mapped[str] = string(30)
    event_id: Mapped[str] = string(120)
    order_id: Mapped[uuid.UUID | None] = fk("payment_orders", null=True)
    kind: Mapped[str] = string(60)
    payload: Mapped[dict[str, Any]] = json_col()


class Payment(TenantEntity):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="positive"),
        CheckConstraint("refunded_paise >= 0 AND refunded_paise <= amount_paise", name="refund_within_amount"),
        Index("ix_payments_day", "tenant_id", "received_on"),
        UniqueConstraint("tenant_id", "idempotency_key"),
    )

    student_id: Mapped[uuid.UUID] = fk("students")
    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    amount_paise: Mapped[int] = money(default=None)
    refunded_paise: Mapped[int] = money()
    mode: Mapped[str] = choice(*MODES)
    reference: Mapped[str] = string(80, default="")
    received_on: Mapped[date] = mapped_column(Date)
    received_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    status: Mapped[str] = choice("received", "bounced", default="received")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    order_id: Mapped[uuid.UUID | None] = fk("payment_orders", null=True)
    idempotency_key: Mapped[str | None] = string(80, null=True)
    note: Mapped[str] = string(240, default="")


class PaymentAllocation(TenantEntity):
    __tablename__ = "payment_allocations"

    payment_id: Mapped[uuid.UUID] = fk("payments", ondelete="CASCADE")
    invoice_id: Mapped[uuid.UUID] = fk("fee_invoices")
    amount_paise: Mapped[int] = money()


class Receipt(TenantEntity):
    """The receipt as issued. The snapshot is never edited, even if the invoice later changes."""

    __tablename__ = "receipts"
    __table_args__ = (UniqueConstraint("tenant_id", "number"), UniqueConstraint("payment_id"))

    number: Mapped[str] = string(30)
    payment_id: Mapped[uuid.UUID] = fk("payments")
    student_id: Mapped[uuid.UUID] = fk("students")
    snapshot: Mapped[dict[str, Any]] = json_col()


class Refund(TenantEntity):
    __tablename__ = "refunds"
    __table_args__ = (UniqueConstraint("tenant_id", "number"), CheckConstraint("amount_paise > 0", name="positive"))

    number: Mapped[str] = string(30)
    payment_id: Mapped[uuid.UUID] = fk("payments")
    student_id: Mapped[uuid.UUID] = fk("students")
    amount_paise: Mapped[int] = money(default=None)
    reason: Mapped[str] = string(300)
    status: Mapped[str] = choice("requested", "approved", "rejected", default="requested", index=True)
    mode: Mapped[str] = choice(*MODES, default="bank_transfer")
    reference: Mapped[str] = string(80, default="")
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_at: Mapped[datetime | None] = moment()


class LedgerEntry(TenantEntity):
    __tablename__ = "fee_ledger"
    __table_args__ = (Index("ix_fee_ledger_student", "tenant_id", "student_id", "created_at"),
                      CheckConstraint("debit_paise >= 0 AND credit_paise >= 0", name="not_negative"))

    student_id: Mapped[uuid.UUID] = fk("students", index=False)
    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    kind: Mapped[str] = choice("invoice", "late_fee", "payment", "refund", "cancellation", "bounce", "adjustment")
    debit_paise: Mapped[int] = money()
    credit_paise: Mapped[int] = money()
    entry_on: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = string(200)
    source_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    created_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class ExpenseCategory(TenantEntity):
    __tablename__ = "expense_categories"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)


class Expense(TenantEntity):
    __tablename__ = "expenses"

    spent_on: Mapped[date] = mapped_column(Date, index=True)
    category_id: Mapped[uuid.UUID] = fk("expense_categories")
    payee: Mapped[str] = string(160)
    description: Mapped[str] = string(300, default="")
    amount_paise: Mapped[int] = money(default=None)
    mode: Mapped[str] = choice(*MODES, default="bank_transfer")
    reference: Mapped[str] = string(80, default="")
    status: Mapped[str] = choice("pending", "approved", "rejected", default="pending", index=True)
    recorded_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    approved_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class BankLine(TenantEntity):
    """A line from an uploaded bank statement, matched to a payment during reconciliation."""

    __tablename__ = "bank_lines"
    __table_args__ = (UniqueConstraint("tenant_id", "fingerprint"),)

    posted_on: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = string(300)
    reference: Mapped[str] = string(80, default="")
    amount_paise: Mapped[int] = money()
    payment_id: Mapped[uuid.UUID | None] = fk("payments", null=True)
    status: Mapped[str] = choice("unmatched", "matched", "ignored", default="unmatched", index=True)
    fingerprint: Mapped[str] = string(64)
