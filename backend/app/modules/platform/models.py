import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Entity, TenantEntity, choice, fk, json_col, long_text, moment, money, string


class Plan(Entity):
    __tablename__ = "plans"

    code: Mapped[str] = string(40, unique=True)
    name: Mapped[str] = string(80)
    tagline: Mapped[str] = string(200, default="")
    monthly_paise: Mapped[int] = money()
    annual_paise: Mapped[int] = money()
    student_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    staff_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    features: Mapped[list[str]] = json_col(list)
    trial_days: Mapped[int] = mapped_column(Integer, default=30)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class Subscription(TenantEntity):
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("tenant_id"),)

    plan_id: Mapped[uuid.UUID] = fk("plans")
    cycle: Mapped[str] = choice("monthly", "annual", default="monthly")
    status: Mapped[str] = choice("trialing", "active", "past_due", "suspended", "cancelled", default="trialing", index=True)
    # The price agreed when the period began. Changing a plan's price never alters a running period.
    price_paise: Mapped[int] = money()
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date, index=True)
    grace_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    next_plan_id: Mapped[uuid.UUID | None] = fk("plans", null=True)
    next_cycle: Mapped[str | None] = choice("monthly", "annual", null=True)
    cancelled_at: Mapped[datetime | None] = moment()
    # Extra features switched on, or off, for this school alone.
    feature_overrides: Mapped[dict[str, bool]] = json_col()


class SaasInvoice(TenantEntity):
    __tablename__ = "saas_invoices"

    number: Mapped[str] = string(40, unique=True)
    description: Mapped[str] = string(200)
    amount_paise: Mapped[int] = money()
    status: Mapped[str] = choice("due", "paid", "void", default="due", index=True)
    issued_on: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    paid_at: Mapped[datetime | None] = moment()


class SaasPayment(TenantEntity):
    __tablename__ = "saas_payments"

    invoice_id: Mapped[uuid.UUID] = fk("saas_invoices")
    amount_paise: Mapped[int] = money()
    method: Mapped[str] = choice("simulated", "bank_transfer", "gateway", default="simulated")
    reference: Mapped[str] = string(80, default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class UsageSnapshot(TenantEntity):
    __tablename__ = "usage_snapshots"
    __table_args__ = (UniqueConstraint("tenant_id", "day"),)

    day: Mapped[date] = mapped_column(Date)
    students: Mapped[int] = mapped_column(Integer, default=0)
    staff: Mapped[int] = mapped_column(Integer, default=0)
    active_users: Mapped[int] = mapped_column(Integer, default=0)
    storage_bytes: Mapped[int] = mapped_column(BigInteger, default=0)


class SupportTicket(TenantEntity):
    __tablename__ = "support_tickets"

    number: Mapped[str] = string(30)
    subject: Mapped[str] = string(200)
    category: Mapped[str] = choice("question", "problem", "billing", "request", default="question")
    priority: Mapped[str] = choice("low", "normal", "high", "urgent", default="normal")
    status: Mapped[str] = choice("open", "waiting", "resolved", "closed", default="open", index=True)
    opened_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    assigned_to: Mapped[uuid.UUID | None] = fk("users", null=True)
    last_reply_at: Mapped[datetime | None] = moment()


class TicketMessage(TenantEntity):
    __tablename__ = "ticket_messages"

    ticket_id: Mapped[uuid.UUID] = fk("support_tickets", ondelete="CASCADE")
    author_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    author_name: Mapped[str] = string(160)
    from_platform: Mapped[bool] = mapped_column(Boolean, default=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = long_text(null=False)


class PlatformNotice(Entity):
    """A message from Satrika to every school, such as planned maintenance."""

    __tablename__ = "platform_notices"

    title: Mapped[str] = string(160)
    body: Mapped[str] = long_text(null=False)
    level: Mapped[str] = choice("info", "important", default="info")
    starts_at: Mapped[datetime] = moment(null=False)
    ends_at: Mapped[datetime | None] = moment()
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)


class PlatformSetting(Entity):
    __tablename__ = "platform_settings"

    key: Mapped[str] = string(60, unique=True)
    value: Mapped[Any] = json_col()


class Lead(Entity):
    """Contact and demo requests from the public website."""

    __tablename__ = "leads"

    kind: Mapped[str] = choice("contact", "demo", default="contact")
    name: Mapped[str] = string(120)
    email: Mapped[str] = string(254)
    phone: Mapped[str | None] = string(20, null=True)
    school: Mapped[str] = string(160, default="")
    students: Mapped[str] = string(40, default="")
    message: Mapped[str] = long_text(null=False, default="")
    status: Mapped[str] = choice("new", "contacted", "converted", "closed", default="new", index=True)
