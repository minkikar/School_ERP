"""Two audiences: a school looking after its own subscription and tickets, and the platform's own console."""

import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, or_, select, text

from app.core import cache
from app.core.audit import audit, changes_of
from app.core.context import Db, Member, PlatformDb, User, require, require_platform
from app.core.crud import page_body, row_dict
from app.core.db import Session, after_commit, platform_session
from app.core.errors import AppError, conflict, invalid, not_found
from app.core.permissions import FEATURES
from app.core.sequence import next_number
from app.modules.identity.models import AuditLog, Membership
from app.modules.identity.models import User as Account
from app.modules.platform import service
from app.modules.platform.models import (
    Lead,
    Plan,
    PlatformNotice,
    PlatformSetting,
    SaasInvoice,
    SaasPayment,
    Subscription,
    SupportTicket,
    TicketMessage,
    UsageSnapshot,
)
from app.modules.tenancy.models import Tenant

router = APIRouter()
Reason = Annotated[str, Field(min_length=5, max_length=400)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanChange(Body):
    plan_id: uuid.UUID
    cycle: Literal["monthly", "annual"]


class TicketBody(Body):
    subject: Annotated[str, Field(min_length=3, max_length=200)]
    category: Literal["question", "problem", "billing", "request"] = "question"
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    body: Annotated[str, Field(min_length=5, max_length=10_000)]


class Reply(Body):
    body: Annotated[str, Field(min_length=1, max_length=10_000)]
    is_internal: bool = False
    status: Literal["open", "waiting", "resolved", "closed"] | None = None


class PlanBody(Body):
    code: Annotated[str, Field(min_length=2, max_length=40, pattern=r"^[a-z0-9_]+$")]
    name: Annotated[str, Field(min_length=2, max_length=80)]
    tagline: Annotated[str, Field(max_length=200)] = ""
    monthly_paise: Annotated[int, Field(ge=0, le=10_000_000_000)]
    annual_paise: Annotated[int, Field(ge=0, le=100_000_000_000)]
    student_limit: Annotated[int, Field(ge=1)] | None = None
    staff_limit: Annotated[int, Field(ge=1)] | None = None
    storage_mb: Annotated[int, Field(ge=100)] | None = None
    features: list[str] = []
    trial_days: Annotated[int, Field(ge=0, le=180)] = 30
    is_public: bool = True
    is_active: bool = True
    position: int = 0


class SchoolStatus(Body):
    status: Literal["active", "suspended"]
    reason: Reason


class Overrides(Body):
    features: dict[str, bool]


class Extend(Body):
    days: Annotated[int, Field(ge=1, le=180)]
    reason: Reason


class PaidBody(Body):
    method: Literal["bank_transfer", "simulated"]
    reference: Annotated[str, Field(min_length=1, max_length=80)]


class NoticeBody(Body):
    title: Annotated[str, Field(min_length=3, max_length=160)]
    body: Annotated[str, Field(min_length=3, max_length=5000)]
    level: Literal["info", "important"] = "info"
    starts_at: datetime
    ends_at: datetime | None = None
    is_published: bool = False


class LeadStatus(Body):
    status: Literal["new", "contacted", "converted", "closed"]


class TeamBody(Body):
    email: EmailStr
    name: Annotated[str, Field(min_length=2, max_length=160)]
    role: Literal["owner", "support", "finance"]


class SettingsBody(Body):
    grace_days: Annotated[int, Field(ge=0, le=90)] | None = None
    invoice_due_days: Annotated[int, Field(ge=0, le=60)] | None = None
    renewal_reminder_days: Annotated[list[Annotated[int, Field(ge=0, le=60)]], Field(max_length=6)] | None = None


# The school's own subscription -----------------------------------------------------------------------------

@router.get("/subscription", tags=["Subscription"], dependencies=[require("subscription.read")])
def my_subscription(db: Db, ctx: Member) -> dict[str, Any]:
    found = service.subscription_of(db, ctx.tenant)
    if not found:
        raise not_found("Subscription")
    subscription, plan = found
    plans = [row_dict(p) for p in db.scalars(select(Plan).where(Plan.is_active, or_(Plan.is_public, Plan.id == plan.id)).order_by(Plan.position))]
    following = db.get(Plan, subscription.next_plan_id) if subscription.next_plan_id else None
    return {"subscription": row_dict(subscription), "plan": row_dict(plan), "next_plan": following.name if following else None, "usage": service.usage(db), "features": sorted(ctx.features), "feature_names": FEATURES, "plans": plans,
            "invoices": [row_dict(i) for i in db.scalars(select(SaasInvoice).order_by(SaasInvoice.issued_on.desc(), SaasInvoice.number.desc()).limit(50))]}


@router.post("/subscription/change", tags=["Subscription"], dependencies=[require("subscription.write")])
def change_plan(body: PlanChange, ctx: Member) -> dict[str, Any]:
    with platform_session(ctx.tenant) as db:
        result = service.change_plan(db, ctx.tenant, body.plan_id, body.cycle)
        audit(db, ctx, "subscription.change", "subscriptions", summary=f"Changed plan, effective {result['effective'].replace('_', ' ')}")
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))
        return result


@router.post("/subscription/invoices/{invoice_id}/pay", tags=["Subscription"], dependencies=[require("subscription.write")])
def pay_invoice(invoice_id: uuid.UUID, ctx: Member) -> dict[str, Any]:
    """Local only: records a simulated payment, clearly labelled as such."""
    with platform_session(ctx.tenant) as db:
        invoice = db.get(SaasInvoice, invoice_id)
        if invoice is None or invoice.tenant_id != ctx.tenant:
            raise not_found("Invoice")
        payment = service.pay_invoice(db, invoice_id, "simulated", f"SIM-{uuid.uuid4().hex[:10].upper()}")
        audit(db, ctx, "subscription.pay", "saas_invoices", invoice_id, summary=f"Simulated payment of {invoice.number}")
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))
        return row_dict(payment)


@router.post("/subscription/cancel", tags=["Subscription"], status_code=204, dependencies=[require("subscription.write")])
def cancel_subscription(ctx: Member) -> None:
    _set_cancel(ctx, True)


@router.post("/subscription/resume", tags=["Subscription"], status_code=204, dependencies=[require("subscription.write")])
def resume_subscription(ctx: Member) -> None:
    _set_cancel(ctx, False)


def _set_cancel(ctx: Any, value: bool) -> None:
    with platform_session(ctx.tenant) as db:
        row = db.scalars(select(Subscription).where(Subscription.tenant_id == ctx.tenant).with_for_update()).one()
        if row.status in ("suspended", "cancelled"):
            raise conflict("This subscription has already ended.")
        row.cancel_at_period_end, row.cancelled_at = value, datetime.now(UTC) if value else None
        audit(db, ctx, "subscription.cancel" if value else "subscription.resume", "subscriptions", row.id, summary=f"Will end on {row.period_end}" if value else "Kept the subscription")


# Support and notices ---------------------------------------------------------------------------------------

@router.get("/support/tickets", tags=["Support"], dependencies=[require("support.use")])
def my_tickets(db: Db, ctx: Member) -> list[dict[str, Any]]:
    query = select(SupportTicket).order_by(SupportTicket.created_at.desc()).limit(100)
    return [row_dict(t) for t in db.scalars(query if ctx.can("school.write") else query.where(SupportTicket.opened_by == ctx.user_id))]


@router.post("/support/tickets", tags=["Support"], status_code=201, dependencies=[require("support.use")])
def open_ticket(body: TicketBody, db: Db, ctx: Member) -> dict[str, Any]:
    cache.limit("ticket", str(ctx.user_id), 10, 3600)
    ticket = SupportTicket(number=next_number(db, "ticket"), subject=body.subject, category=body.category, priority=body.priority, opened_by=ctx.user_id, last_reply_at=datetime.now(UTC))
    db.add(ticket)
    db.flush()
    db.add(TicketMessage(ticket_id=ticket.id, author_id=ctx.user_id, author_name=ctx.name, body=body.body))
    audit(db, ctx, "support.open", "support_tickets", ticket.id, summary=f"Opened {ticket.number}")
    return row_dict(ticket)


def _ticket(db: Session, ctx: Any, ticket_id: uuid.UUID) -> SupportTicket:
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None or (ticket.opened_by != ctx.user_id and not ctx.can("school.write")):
        raise not_found("Ticket")
    return ticket


@router.get("/support/tickets/{ticket_id}", tags=["Support"], dependencies=[require("support.use")])
def read_ticket(ticket_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    ticket = _ticket(db, ctx, ticket_id)
    return row_dict(ticket) | {"messages": [row_dict(m) for m in db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket_id, TicketMessage.is_internal.is_(False)).order_by(TicketMessage.created_at))]}


@router.post("/support/tickets/{ticket_id}/reply", tags=["Support"], status_code=201, dependencies=[require("support.use")])
def reply_ticket(ticket_id: uuid.UUID, body: Reply, db: Db, ctx: Member) -> dict[str, Any]:
    ticket = _ticket(db, ctx, ticket_id)
    if ticket.status == "closed":
        raise conflict("This ticket is closed. Open a new one.")
    message = TicketMessage(ticket_id=ticket_id, author_id=ctx.user_id, author_name=ctx.name, body=body.body)
    ticket.status, ticket.last_reply_at = "open", datetime.now(UTC)
    db.add(message)
    db.flush()
    return row_dict(message)


@router.get("/platform-notices", tags=["Support"])
def current_notices(db: Db, ctx: Member) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return [row_dict(n) for n in db.scalars(select(PlatformNotice).where(PlatformNotice.is_published, PlatformNotice.starts_at <= now, or_(PlatformNotice.ends_at.is_(None), PlatformNotice.ends_at > now)).order_by(PlatformNotice.starts_at.desc()))]


# Platform console ------------------------------------------------------------------------------------------

ANY, OWNER, FINANCE, SUPPORT = [require_platform()], [require_platform("owner")], [require_platform("finance")], [require_platform("support")]
CONSOLE = ["Platform console"]


@router.get("/platform/dashboard", tags=CONSOLE, dependencies=ANY)
def dashboard(db: PlatformDb) -> dict[str, Any]:
    today = date.today()
    schools = dict(db.execute(select(Tenant.status, func.count()).group_by(Tenant.status)).tuples().all())
    states = dict(db.execute(select(Subscription.status, func.count()).group_by(Subscription.status)).tuples().all())
    by_plan = [{"plan": n, "schools": c} for n, c in db.execute(select(Plan.name, func.count(Subscription.id)).join(Subscription, Subscription.plan_id == Plan.id).group_by(Plan.id, Plan.name, Plan.position).order_by(Plan.position))]
    month = func.date_trunc("month", SaasPayment.created_at)
    revenue = [{"month": m.date(), "amount_paise": int(a), "simulated_paise": int(s or 0)} for m, a, s in db.execute(select(month, func.sum(SaasPayment.amount_paise), func.sum(SaasPayment.amount_paise).filter(SaasPayment.is_simulated)).group_by(month).order_by(month))]
    usage = [{"day": d, "students": int(s), "active_users": int(u), "storage_bytes": int(b)} for d, s, u, b in db.execute(select(UsageSnapshot.day, func.sum(UsageSnapshot.students), func.sum(UsageSnapshot.active_users), func.sum(UsageSnapshot.storage_bytes)).where(UsageSnapshot.day >= today - timedelta(days=60)).group_by(UsageSnapshot.day).order_by(UsageSnapshot.day))]
    ending = [{"id": t.id, "name": t.name, "ends_on": s.period_end} for s, t in db.execute(select(Subscription, Tenant).join(Tenant, Tenant.id == Subscription.tenant_id).where(Subscription.status == "trialing", Subscription.period_end <= today + timedelta(days=14)).order_by(Subscription.period_end).limit(10))]
    mrr = service.mrr_paise(db)
    decided = states.get("active", 0) + states.get("past_due", 0) + states.get("suspended", 0) + states.get("cancelled", 0)
    return {"schools": schools, "subscriptions": states, "by_plan": by_plan, "mrr_paise": mrr, "arr_paise": mrr * 12, "revenue": revenue, "usage": usage, "trials_ending": ending,
            "retention_percent": round((states.get("active", 0) + states.get("past_due", 0)) * 100 / decided, 1) if decided else None, "due_paise": int(db.scalar(select(func.coalesce(func.sum(SaasInvoice.amount_paise), 0)).where(SaasInvoice.status == "due")) or 0),
            "tickets_open": db.scalar(select(func.count(SupportTicket.id)).where(SupportTicket.status == "open")), "leads_new": db.scalar(select(func.count(Lead.id)).where(Lead.status == "new"))}


@router.get("/platform/schools", tags=CONSOLE, dependencies=ANY)
def schools(db: PlatformDb, q: str = "", status: str = "", page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 25) -> dict[str, Any]:
    from app.modules.people.models import Student

    query = select(Tenant, Subscription, Plan.name).outerjoin(Subscription, Subscription.tenant_id == Tenant.id).outerjoin(Plan, Plan.id == Subscription.plan_id)
    if q.strip():
        query = query.where(or_(Tenant.name.ilike(f"%{q.strip()}%"), Tenant.city.ilike(f"%{q.strip()}%"), Tenant.email.ilike(f"%{q.strip()}%")))
    if status:
        query = query.where(Tenant.status == status)
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(Tenant.id).subquery())) or 0
    rows = db.execute(query.order_by(Tenant.created_at.desc()).limit(page_size).offset((page - 1) * page_size)).all()
    students = dict(db.execute(select(Student.tenant_id, func.count()).where(Student.tenant_id.in_([t.id for t, *_ in rows]), Student.status == "active", Student.deleted_at.is_(None)).group_by(Student.tenant_id)).tuples().all())
    return page_body([{"id": t.id, "name": t.name, "city": t.city, "state": t.state, "status": t.status, "email": t.email, "created_at": t.created_at, "plan": p, "subscription": s.status if s else None, "period_end": s.period_end if s else None, "students": students.get(t.id, 0)} for t, s, p in rows], total, page, page_size)


def _school(db: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise not_found("School")
    return tenant


@router.get("/platform/schools/{tenant_id}", tags=CONSOLE, dependencies=ANY)
def read_school(tenant_id: uuid.UUID, db: PlatformDb) -> dict[str, Any]:
    """Counts and billing only. Platform staff can't open a school's student records from here."""
    tenant, found = _school(db, tenant_id), service.subscription_of(db, tenant_id)
    usage = db.scalars(select(UsageSnapshot).where(UsageSnapshot.tenant_id == tenant_id).order_by(UsageSnapshot.day.desc()).limit(60)).all()
    return {"school": row_dict(tenant, ("settings",)), "subscription": row_dict(found[0]) if found else None, "plan": row_dict(found[1]) if found else None, "features": sorted(service.plan_features(db, tenant_id)), "feature_names": FEATURES,
            "usage": [row_dict(u) for u in reversed(usage)], "users": db.scalar(select(func.count(Membership.id)).where(Membership.tenant_id == tenant_id)),
            "invoices": [row_dict(i) for i in db.scalars(select(SaasInvoice).where(SaasInvoice.tenant_id == tenant_id).order_by(SaasInvoice.issued_on.desc()).limit(24))],
            "tickets": [row_dict(t) for t in db.scalars(select(SupportTicket).where(SupportTicket.tenant_id == tenant_id).order_by(SupportTicket.created_at.desc()).limit(10))]}


@router.post("/platform/schools/{tenant_id}/status", tags=CONSOLE, dependencies=SUPPORT)
def set_school_status(tenant_id: uuid.UUID, body: SchoolStatus, db: PlatformDb, ctx: User) -> dict[str, Any]:
    tenant = _school(db, tenant_id)
    before, tenant.status = tenant.status, body.status
    audit(db, ctx, "platform.school_status", "tenants", tenant.id, tenant_id=tenant.id, summary=f"{tenant.name}: {before} to {body.status}", changes={"reason": [None, body.reason]})
    after_commit(db, lambda: cache.bump_tenant(tenant_id))
    db.flush()
    return row_dict(tenant, ("settings",))


@router.put("/platform/schools/{tenant_id}/features", tags=CONSOLE, dependencies=OWNER)
def override_features(tenant_id: uuid.UUID, body: Overrides, db: PlatformDb, ctx: User) -> dict[str, Any]:
    if set(body.features) - set(FEATURES):
        raise invalid("Unknown feature.", features="Not valid.")
    row = db.scalars(select(Subscription).where(Subscription.tenant_id == tenant_id).with_for_update()).first()
    if row is None:
        raise not_found("Subscription")
    audit(db, ctx, "platform.features", "subscriptions", row.id, tenant_id=tenant_id, summary="Changed features for this school", changes={"features": [row.feature_overrides, body.features]})
    row.feature_overrides = body.features
    after_commit(db, lambda: cache.bump_tenant(tenant_id))
    db.flush()
    return {"features": sorted(service.plan_features(db, tenant_id))}


@router.post("/platform/schools/{tenant_id}/extend", tags=CONSOLE, dependencies=FINANCE)
def extend(tenant_id: uuid.UUID, body: Extend, db: PlatformDb, ctx: User) -> dict[str, Any]:
    """Longer trial, or more time to pay."""
    row = db.scalars(select(Subscription).where(Subscription.tenant_id == tenant_id).with_for_update()).first()
    if row is None:
        raise not_found("Subscription")
    if row.status == "trialing":
        row.period_end += timedelta(days=body.days)
    elif row.status in ("past_due", "suspended"):
        row.status, row.grace_until = "past_due", date.today() + timedelta(days=body.days)
        _school(db, tenant_id).status = "active"
    else:
        raise conflict("Only a trial or a late payment can be extended.")
    audit(db, ctx, "platform.extend", "subscriptions", row.id, tenant_id=tenant_id, summary=f"Extended by {body.days} days", changes={"reason": [None, body.reason]})
    after_commit(db, lambda: cache.bump_tenant(tenant_id))
    db.flush()
    return row_dict(row)


@router.get("/platform/plans", tags=CONSOLE, dependencies=ANY)
def plans(db: PlatformDb) -> dict[str, Any]:
    used = dict(db.execute(select(Subscription.plan_id, func.count()).group_by(Subscription.plan_id)).tuples().all())
    return {"features": FEATURES, "plans": [row_dict(p) | {"schools": used.get(p.id, 0)} for p in db.scalars(select(Plan).order_by(Plan.position))]}


@router.post("/platform/plans", tags=CONSOLE, status_code=201, dependencies=OWNER)
def create_plan(body: PlanBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    return _save_plan(db, ctx, Plan(), body)


@router.put("/platform/plans/{plan_id}", tags=CONSOLE, dependencies=OWNER)
def update_plan(plan_id: uuid.UUID, body: PlanBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise not_found("Plan")
    return _save_plan(db, ctx, plan, body)


def _save_plan(db: Session, ctx: Any, plan: Plan, body: PlanBody) -> dict[str, Any]:
    if set(body.features) - set(FEATURES):
        raise invalid("Unknown feature.", features="Not valid.")
    for name, value in body.model_dump().items():
        setattr(plan, name, value)
    changed = changes_of(plan)
    db.add(plan)
    db.flush()
    audit(db, ctx, "platform.plan", "plans", plan.id, summary=f"Saved plan {plan.name}", changes=changed)
    schools = list(db.scalars(select(Subscription.tenant_id).where(Subscription.plan_id == plan.id)))
    after_commit(db, lambda: [cache.bump_tenant(s) for s in schools] and None)
    return row_dict(plan)


@router.get("/platform/invoices", tags=CONSOLE, dependencies=FINANCE)
def invoices(db: PlatformDb, status: str = "", page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 25) -> dict[str, Any]:
    query = select(SaasInvoice, Tenant.name).join(Tenant, Tenant.id == SaasInvoice.tenant_id)
    if status:
        query = query.where(SaasInvoice.status == status)
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(SaasInvoice.id).subquery())) or 0
    return page_body([row_dict(i, ()) | {"school": n} for i, n in db.execute(query.order_by(SaasInvoice.issued_on.desc(), SaasInvoice.number.desc()).limit(page_size).offset((page - 1) * page_size))], total, page, page_size)


@router.post("/platform/invoices/{invoice_id}/paid", tags=CONSOLE, dependencies=FINANCE)
def mark_paid(invoice_id: uuid.UUID, body: PaidBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    payment = service.pay_invoice(db, invoice_id, body.method, body.reference)
    audit(db, ctx, "platform.invoice_paid", "saas_invoices", invoice_id, tenant_id=payment.tenant_id, summary=f"Recorded payment {body.reference}")
    after_commit(db, lambda: cache.bump_tenant(payment.tenant_id))
    return row_dict(payment)


@router.get("/platform/tickets", tags=CONSOLE, dependencies=ANY)
def tickets(db: PlatformDb, status: str = "open") -> list[dict[str, Any]]:
    query = select(SupportTicket, Tenant.name, Account.full_name).join(Tenant, Tenant.id == SupportTicket.tenant_id).outerjoin(Account, Account.id == SupportTicket.opened_by)
    if status != "all":
        query = query.where(SupportTicket.status == status)
    return [row_dict(t, ()) | {"school": n, "opened_by_name": u} for t, n, u in db.execute(query.order_by(SupportTicket.last_reply_at.desc()).limit(200))]


@router.get("/platform/tickets/{ticket_id}", tags=CONSOLE, dependencies=ANY)
def console_ticket(ticket_id: uuid.UUID, db: PlatformDb) -> dict[str, Any]:
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise not_found("Ticket")
    return row_dict(ticket) | {"school": _school(db, ticket.tenant_id).name, "messages": [row_dict(m) for m in db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket_id).order_by(TicketMessage.created_at))]}


@router.post("/platform/tickets/{ticket_id}/reply", tags=CONSOLE, status_code=201, dependencies=SUPPORT)
def console_reply(ticket_id: uuid.UUID, body: Reply, db: PlatformDb, ctx: User) -> dict[str, Any]:
    ticket = db.scalars(select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()).first()
    if ticket is None:
        raise not_found("Ticket")
    message = TicketMessage(tenant_id=ticket.tenant_id, ticket_id=ticket_id, author_id=ctx.user_id, author_name=ctx.name, from_platform=True, is_internal=body.is_internal, body=body.body)
    db.add(message)
    ticket.assigned_to, ticket.last_reply_at = ticket.assigned_to or ctx.user_id, datetime.now(UTC)
    ticket.status = body.status or ("waiting" if not body.is_internal else ticket.status)
    audit(db, ctx, "platform.ticket_reply", "support_tickets", ticket.id, tenant_id=ticket.tenant_id, summary=f"Replied to {ticket.number}")
    db.flush()
    return row_dict(message)


@router.get("/platform/notices", tags=CONSOLE, dependencies=ANY)
def list_notices(db: PlatformDb) -> list[dict[str, Any]]:
    return [row_dict(n) for n in db.scalars(select(PlatformNotice).order_by(PlatformNotice.starts_at.desc()).limit(100))]


@router.post("/platform/notices", tags=CONSOLE, status_code=201, dependencies=SUPPORT)
def create_notice(body: NoticeBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    notice = PlatformNotice(**body.model_dump())
    db.add(notice)
    db.flush()
    audit(db, ctx, "platform.notice", "platform_notices", notice.id, summary=f"Wrote “{notice.title}”")
    return row_dict(notice)


@router.put("/platform/notices/{notice_id}", tags=CONSOLE, dependencies=SUPPORT)
def update_notice(notice_id: uuid.UUID, body: NoticeBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    notice = db.get(PlatformNotice, notice_id)
    if notice is None:
        raise not_found("Notice")
    for name, value in body.model_dump().items():
        setattr(notice, name, value)
    audit(db, ctx, "platform.notice", "platform_notices", notice.id, summary=f"Changed “{notice.title}”")
    db.flush()
    return row_dict(notice)


@router.get("/platform/leads", tags=CONSOLE, dependencies=ANY)
def leads(db: PlatformDb) -> list[dict[str, Any]]:
    return [row_dict(x) for x in db.scalars(select(Lead).order_by(Lead.created_at.desc()).limit(300))]


@router.patch("/platform/leads/{lead_id}", tags=CONSOLE, dependencies=SUPPORT)
def update_lead(lead_id: uuid.UUID, body: LeadStatus, db: PlatformDb) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise not_found("Lead")
    lead.status = body.status
    db.flush()
    return row_dict(lead)


@router.get("/platform/audit", tags=CONSOLE, dependencies=OWNER)
def platform_audit(db: PlatformDb, q: str = "", tenant_id: uuid.UUID | None = None, page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 50) -> dict[str, Any]:
    """Platform actions, sign-in failures and subscription changes. A school's own log stays with the school."""
    query = select(AuditLog, Tenant.name).outerjoin(Tenant, Tenant.id == AuditLog.tenant_id).where(or_(AuditLog.action.like("platform.%"), AuditLog.action.like("auth.%"), AuditLog.action.like("subscription.%"), AuditLog.action == "school.register"))
    if q.strip():
        query = query.where(or_(AuditLog.summary.ilike(f"%{q.strip()}%"), AuditLog.actor.ilike(f"%{q.strip()}%"), Tenant.name.ilike(f"%{q.strip()}%")))
    if tenant_id:
        query = query.where(AuditLog.tenant_id == tenant_id)
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(AuditLog.id).subquery())) or 0
    return page_body([row_dict(a, ()) | {"school": n} for a, n in db.execute(query.order_by(AuditLog.created_at.desc()).limit(page_size).offset((page - 1) * page_size))], total, page, page_size)


@router.get("/platform/team", tags=CONSOLE, dependencies=OWNER)
def team(db: PlatformDb) -> list[dict[str, Any]]:
    return [{"id": u.id, "name": u.full_name, "email": u.email, "role": u.platform_role, "status": u.status, "last_login_at": u.last_login_at} for u in db.scalars(select(Account).where(Account.platform_role.is_not(None)).order_by(Account.full_name))]


@router.post("/platform/team", tags=CONSOLE, status_code=201, dependencies=OWNER)
def add_team_member(body: TeamBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    from app.modules.identity.service import find_user, issue_token, mail_link

    user = find_user(db, body.email)
    if user and user.platform_role:
        raise conflict("This person is already on the team.")
    if user is None:
        user = Account(full_name=body.name, email=body.email.lower(), status="active")
        db.add(user)
        db.flush()
        mail_link(db, user, "You have been added to the Satrika team", "Choose a password to sign in:", f"/reset-password?token={issue_token(db, user, 'reset_password', 72)}", "The link works for three days.")
    user.platform_role = body.role
    audit(db, ctx, "platform.team_add", "users", user.id, summary=f"Added {user.full_name} as {body.role}")
    db.flush()
    return {"id": user.id}


@router.delete("/platform/team/{user_id}", tags=CONSOLE, status_code=204, dependencies=OWNER)
def remove_team_member(user_id: uuid.UUID, db: PlatformDb, ctx: User) -> None:
    from app.modules.identity.service import revoke_sessions

    user = db.get(Account, user_id)
    if user is None or not user.platform_role:
        raise not_found("Team member")
    if user.id == ctx.user_id:
        raise conflict("You can't remove yourself.")
    user.platform_role = None
    revoke_sessions(db, user.id, "removed_from_team")
    audit(db, ctx, "platform.team_remove", "users", user.id, summary=f"Removed {user.full_name} from the team")


@router.get("/platform/settings", tags=CONSOLE, dependencies=ANY)
def read_settings(db: PlatformDb) -> dict[str, Any]:
    from app.core.config import settings

    return {**{k: service.setting(db, k) for k in service.DEFAULT_SETTINGS}, "integrations": [
        {"name": "Email", "provider": "Mailpit (local inbox)", "state": "local"}, {"name": "SMS", "provider": settings.sms_provider, "state": "simulated" if settings.sms_provider == "local" else "not installed"},
        {"name": "WhatsApp", "provider": settings.whatsapp_provider, "state": "simulated" if settings.whatsapp_provider == "local" else "not installed"}, {"name": "Push", "provider": settings.push_provider, "state": "simulated" if settings.push_provider == "local" else "not installed"},
        {"name": "Payments", "provider": settings.payment_provider, "state": "simulated" if settings.payment_provider == "local" else "not installed"}]}


@router.patch("/platform/settings", tags=CONSOLE, dependencies=OWNER)
def update_settings(body: SettingsBody, db: PlatformDb, ctx: User) -> dict[str, Any]:
    for key, value in body.model_dump(exclude_none=True).items():
        row = db.scalars(select(PlatformSetting).where(PlatformSetting.key == key)).first() or PlatformSetting(key=key)
        row.value = value
        db.add(row)
    audit(db, ctx, "platform.settings", "platform_settings", summary="Changed platform settings", changes={k: [None, v] for k, v in body.model_dump(exclude_none=True).items()})
    db.flush()
    return read_settings(db)


@router.get("/platform/system", tags=CONSOLE, dependencies=ANY)
def system(db: PlatformDb) -> dict[str, Any]:
    """Health of this installation, measured now."""
    from app.core import storage
    from app.core.config import settings
    from app.modules.communication.models import Delivery

    checks: dict[str, Any] = {}
    for name, probe in (("PostgreSQL", lambda: db.scalar(text("SELECT current_setting('server_version')"))), ("Redis", lambda: cache.client.info("server")["redis_version"]), ("Object storage", lambda: "ready" if storage.client.bucket_exists(settings.s3_bucket) else None)):  # type: ignore[index]
        try:
            detail = probe()
            checks[name] = {"ok": detail is not None, "detail": str(detail or "Bucket is missing")}
        except Exception as exc:
            checks[name] = {"ok": False, "detail": type(exc).__name__}
    try:
        queue = {"waiting": int(cache.client.llen("satrika-jobs:default") or 0), "failed": int(cache.client.zcard("satrika-jobs:default.XQ") or 0)}  # type: ignore[arg-type]
    except Exception as exc:
        raise AppError(503, "unavailable", "Redis is not responding.") from exc
    folder = Path("/srv/backups")
    files = sorted(folder.glob("*.dump"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.is_dir() else []
    biggest = [{"table": n, "rows": int(r), "bytes": int(b)} for n, r, b in db.execute(text("SELECT relname, n_live_tup, pg_total_relation_size(relid) FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 10"))]
    return {"services": checks, "queue": queue, "database_bytes": db.scalar(text("SELECT pg_database_size(current_database())")), "migration": db.scalar(text("SELECT version_num FROM alembic_version")), "tables": biggest,
            "messages": dict(db.execute(select(Delivery.status, func.count()).group_by(Delivery.status)).tuples().all()), "backups": [{"name": f.name, "bytes": f.stat().st_size, "at": datetime.fromtimestamp(f.stat().st_mtime, UTC)} for f in files[:10]]}
