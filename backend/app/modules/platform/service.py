"""Plans, subscriptions and limits: what each school has bought and what that allows."""

import calendar
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import cache
from app.core.errors import AppError, conflict, invalid
from app.core.permissions import FEATURES
from app.modules.people.models import Employee, Student
from app.modules.platform.models import Plan, PlatformSetting, SaasInvoice, SaasPayment, Subscription
from app.modules.tenancy.models import Tenant

DEFAULT_SETTINGS = {"grace_days": 14, "renewal_reminder_days": [14, 7, 1], "invoice_due_days": 7}

# Used once, to fill an empty table. After that the platform owner edits plans in the console.
STARTING_PLANS: list[dict[str, Any]] = [
    {"code": "starter", "name": "Starter", "tagline": "For one school getting off paper registers", "monthly_paise": 249_900,
     "annual_paise": 2_499_000, "student_limit": 400, "staff_limit": 40, "storage_mb": 5_120, "features": ["lms", "library"], "position": 1},
    {"code": "professional", "name": "Professional", "tagline": "For schools that run every department in one place",
     "monthly_paise": 699_900, "annual_paise": 6_999_000, "student_limit": 1_500, "staff_limit": 150, "storage_mb": 51_200,
     "features": ["lms", "library", "payroll", "transport", "inventory", "white_label"], "position": 2},
    {"code": "enterprise", "name": "Enterprise", "tagline": "For trusts with several campuses or a hostel", "monthly_paise": 1_799_900,
     "annual_paise": 17_999_000, "student_limit": None, "staff_limit": None, "storage_mb": 512_000, "features": list(FEATURES), "position": 3},
]


def setting(db: Session, key: str) -> Any:
    row = db.scalar(select(PlatformSetting).where(PlatformSetting.key == key))
    return row.value if row else DEFAULT_SETTINGS[key]


def subscription_of(db: Session, tenant_id: uuid.UUID) -> tuple[Subscription, Plan] | None:
    row = db.execute(select(Subscription, Plan).join(Plan, Plan.id == Subscription.plan_id)
                     .where(Subscription.tenant_id == tenant_id)).first()
    return (row[0], row[1]) if row else None


def current_plan(db: Session) -> Plan | None:
    found = subscription_of(db, db.info["tenant_id"])
    return found[1] if found else None


def plan_features(db: Session, tenant_id: uuid.UUID) -> set[str]:
    found = subscription_of(db, tenant_id)
    if not found:
        return set()
    subscription, plan = found
    features = set(plan.features)
    for name, enabled in subscription.feature_overrides.items():
        (features.add if enabled else features.discard)(name)
    return features & set(FEATURES)


def usage(db: Session) -> dict[str, int]:
    """Live counts for the school in scope."""
    from app.core.storage import used_bytes

    return {
        "students": db.scalar(select(func.count(Student.id)).where(Student.status == "active", Student.deleted_at.is_(None))) or 0,
        "staff": db.scalar(select(func.count(Employee.id)).where(Employee.status != "left", Employee.deleted_at.is_(None))) or 0,
        "storage_bytes": used_bytes(db),
    }


def enforce_limit(db: Session, kind: str, adding: int = 1) -> None:
    """Refuse to go over the plan. Existing records are never touched, even after a downgrade.

    The advisory lock makes two simultaneous admissions queue, so neither can slip past the last seat."""
    plan = current_plan(db)
    limit = getattr(plan, f"{kind.removesuffix('s') if kind == 'students' else kind}_limit") if plan else None
    if limit is None:
        return
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{kind}:{db.info['tenant_id']}"))))
    used = usage(db)[kind]
    if used + adding > limit:
        raise AppError(402, "limit_reached", f"The {plan.name if plan else ''} plan allows {limit:,} {kind}. "
                                             f"You have {used:,}. Upgrade the plan to add more.")


def add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def period_end(start: date, cycle: str) -> date:
    return add_months(start, 12 if cycle == "annual" else 1) - timedelta(days=1)


def price(plan: Plan, cycle: str) -> int:
    return plan.annual_paise if cycle == "annual" else plan.monthly_paise


def start_trial(db: Session, tenant_id: uuid.UUID, plan_code: str = "professional") -> Subscription:
    plan = db.scalars(select(Plan).where(Plan.code == plan_code, Plan.is_active)).first()
    if plan is None:
        raise conflict("No plan is available for sign-up. Contact Satrika.")
    today = date.today()
    subscription = Subscription(tenant_id=tenant_id, plan_id=plan.id, status="trialing", price_paise=plan.monthly_paise,
                                period_start=today, period_end=today + timedelta(days=plan.trial_days))
    db.add(subscription)
    db.flush()
    return subscription


def _invoice(db: Session, subscription: Subscription, plan: Plan, cycle: str, start: date, amount: int, text: str) -> SaasInvoice:
    today = date.today()
    count = db.scalar(select(func.count(SaasInvoice.id))) or 0
    invoice = SaasInvoice(tenant_id=subscription.tenant_id, number=f"SAT-{today:%y%m}-{count + 1:05d}", description=text,
                          amount_paise=amount, issued_on=today, due_on=today + timedelta(days=setting(db, "invoice_due_days")),
                          period_start=start, period_end=period_end(start, cycle))
    db.add(invoice)
    db.flush()
    return invoice


def change_plan(db: Session, tenant_id: uuid.UUID, plan_id: uuid.UUID, cycle: str) -> dict[str, Any]:
    """Upgrades take effect now, with credit for unused days. Downgrades wait for the period to end."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("saas-billing"))))
    subscription = db.scalars(select(Subscription).where(Subscription.tenant_id == tenant_id).with_for_update()).one()
    current, target = db.get_one(Plan, subscription.plan_id), db.get(Plan, plan_id)
    if target is None or not target.is_active:
        raise invalid("Choose an available plan.", plan_id="Not available.")
    if cycle not in ("monthly", "annual"):
        raise invalid("Choose monthly or annual billing.", cycle="Not valid.")
    if target.id == current.id and cycle == subscription.cycle and subscription.status == "active":
        raise conflict("You are already on this plan.")
    today, new_price = date.today(), price(target, cycle)
    subscription.cancel_at_period_end, subscription.cancelled_at = False, None
    if subscription.status == "active" and new_price < subscription.price_paise:
        subscription.next_plan_id, subscription.next_cycle = target.id, cycle
        return {"effective": "period_end", "on": subscription.period_end + timedelta(days=1), "invoice_id": None}
    credit = 0
    if subscription.status == "active":
        total_days = (subscription.period_end - subscription.period_start).days + 1
        left = max(0, (subscription.period_end - today).days)
        credit = subscription.price_paise * left // total_days
    amount = max(0, new_price - credit)
    invoice = _invoice(db, subscription, target, cycle, today, amount, f"{target.name}, {cycle} plan")
    subscription.plan_id, subscription.cycle, subscription.price_paise = target.id, cycle, new_price
    subscription.next_plan_id = subscription.next_cycle = None
    subscription.period_start, subscription.period_end = invoice.period_start, invoice.period_end
    subscription.status, subscription.grace_until = "active", invoice.due_on
    db.flush()
    return {"effective": "now", "on": today, "invoice_id": invoice.id, "credit_paise": credit}


def pay_invoice(db: Session, invoice_id: uuid.UUID, method: str, reference: str) -> SaasPayment:
    invoice = db.scalars(select(SaasInvoice).where(SaasInvoice.id == invoice_id).with_for_update()).first()
    if invoice is None or invoice.status != "due":
        raise conflict("This invoice is not awaiting payment.")
    invoice.status, invoice.paid_at = "paid", datetime.now(UTC)
    payment = SaasPayment(tenant_id=invoice.tenant_id, invoice_id=invoice.id, amount_paise=invoice.amount_paise, method=method,
                          reference=reference, is_simulated=method == "simulated")
    db.add(payment)
    db.flush()
    unpaid = db.scalar(select(func.count(SaasInvoice.id)).where(SaasInvoice.tenant_id == invoice.tenant_id, SaasInvoice.status == "due"))
    if not unpaid:
        subscription = db.scalars(select(Subscription).where(Subscription.tenant_id == invoice.tenant_id).with_for_update()).one()
        subscription.grace_until = None
        if subscription.status in ("past_due", "suspended"):
            subscription.status = "active"
            tenant = db.get_one(Tenant, invoice.tenant_id)
            if tenant.status == "suspended":
                tenant.status = "active"
    return payment


def roll_subscriptions(db: Session, today: date) -> dict[str, int]:
    """Nightly: end trials and periods, issue renewals, start grace, suspend after grace."""
    from app.core.audit import audit

    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("saas-billing"))))
    counts = {"renewed": 0, "past_due": 0, "suspended": 0, "cancelled": 0}
    grace = timedelta(days=setting(db, "grace_days"))
    touched: set[uuid.UUID] = set()
    for subscription in db.scalars(select(Subscription).where(Subscription.status.in_(("trialing", "active", "past_due"))).with_for_update()):
        tenant = db.get_one(Tenant, subscription.tenant_id)
        before = subscription.status
        if subscription.status in ("trialing", "active") and subscription.period_end < today:
            if subscription.cancel_at_period_end:
                subscription.status = tenant.status = "cancelled"
                counts["cancelled"] += 1
            elif subscription.status == "trialing":
                subscription.status, subscription.grace_until = "past_due", today + grace
                counts["past_due"] += 1
            else:
                plan = db.get_one(Plan, subscription.next_plan_id or subscription.plan_id)
                cycle = subscription.next_cycle or subscription.cycle
                start = subscription.period_end + timedelta(days=1)
                invoice = _invoice(db, subscription, plan, cycle, start, price(plan, cycle), f"{plan.name}, {cycle} renewal")
                subscription.plan_id, subscription.cycle, subscription.price_paise = plan.id, cycle, invoice.amount_paise
                subscription.period_start, subscription.period_end = invoice.period_start, invoice.period_end
                subscription.next_plan_id = subscription.next_cycle = None
                subscription.grace_until = invoice.due_on
                counts["renewed"] += 1
        elif subscription.status == "active" and subscription.grace_until and subscription.grace_until < today:
            subscription.status, subscription.grace_until = "past_due", today + grace
            counts["past_due"] += 1
        elif subscription.status == "past_due" and subscription.grace_until and subscription.grace_until < today:
            subscription.status = tenant.status = "suspended"
            counts["suspended"] += 1
        if subscription.status != before or subscription in db.dirty:
            touched.add(tenant.id)
        if subscription.status != before:
            audit(db, None, "subscription.status", "subscriptions", subscription.id, tenant_id=tenant.id,
                  summary=f"Subscription moved from {before} to {subscription.status}")
    db.flush()
    for tenant_id in touched:
        cache.bump_tenant(tenant_id)
    return counts


def mrr_paise(db: Session) -> int:
    """Monthly recurring revenue of paying schools. An annual plan counts as one twelfth."""
    total = 0
    for cycle, amount in db.execute(select(Subscription.cycle, func.sum(Subscription.price_paise))
                                    .where(Subscription.status.in_(("active", "past_due")), Subscription.price_paise > 0,
                                           Subscription.tenant_id.in_(select(SaasInvoice.tenant_id).where(SaasInvoice.status == "paid")))
                                    .group_by(Subscription.cycle)):
        total += int(amount) // (12 if cycle == "annual" else 1)
    return total
