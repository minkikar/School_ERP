import uuid
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, invalid, not_found
from app.core.export import rupees
from app.modules.canteen.models import CanteenItem, CanteenMenu, CanteenSale, MealPlan, MealSubscription
from app.modules.fees import service as fees
from app.modules.inventory.router import move_stock
from app.modules.people.models import Student

router = APIRouter()
TAG = ["Canteen"]
describe(CanteenItem, lambda t: t.name, ("name",), "canteen.read")
describe(MealPlan, lambda t: t.name, ("name",), "canteen.read")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Line(Body):
    item_id: uuid.UUID
    quantity: Annotated[int, Field(ge=1, le=100)]


class Sale(Body):
    student_id: uuid.UUID | None = None
    paid_by: Literal["balance", "cash"]
    lines: Annotated[list[Line], Field(min_length=1, max_length=30)]


class TopUp(Body):
    student_id: uuid.UUID
    amount_paise: Annotated[int, Field(gt=0, le=1_000_000)]


class Bill(Body):
    month: date
    due_on: date


def balance(db: Session, student_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(CanteenSale.amount_paise), 0)).where(CanteenSale.student_id == student_id, CanteenSale.paid_by == "balance")) or 0)


@router.get("/canteen/summary", tags=TAG, dependencies=[require("canteen.read")])
def summary(db: Db) -> dict[str, Any]:
    today = date.today()
    sold = select(func.coalesce(func.sum(func.abs(CanteenSale.amount_paise)), 0)).where(CanteenSale.kind == "purchase")
    top = [{"item": n, "quantity": int(q)} for n, q in db.execute(select(CanteenItem.name, func.sum(CanteenSale.quantity)).join(CanteenSale, CanteenSale.item_id == CanteenItem.id).where(
        CanteenSale.sold_on >= today - timedelta(days=30), CanteenSale.kind == "purchase").group_by(CanteenItem.name).order_by(func.sum(CanteenSale.quantity).desc()).limit(8))]
    days = [{"date": d, "amount_paise": int(a)} for d, a in db.execute(select(CanteenSale.sold_on, func.sum(func.abs(CanteenSale.amount_paise))).where(CanteenSale.kind == "purchase", CanteenSale.sold_on >= today - timedelta(days=30)).group_by(CanteenSale.sold_on).order_by(CanteenSale.sold_on))]
    return {"today_paise": int(db.scalar(sold.where(CanteenSale.sold_on == today)) or 0), "month_paise": int(db.scalar(sold.where(CanteenSale.sold_on >= today.replace(day=1))) or 0), "top_items": top, "by_day": days,
            "subscribers": db.scalar(select(func.count(MealSubscription.id)).where(MealSubscription.starts_on <= today, (MealSubscription.ends_on.is_(None)) | (MealSubscription.ends_on >= today)))}


@router.get("/canteen/students/{student_id}", tags=TAG, dependencies=[require("canteen.read")])
def student_card(student_id: uuid.UUID, db: Db) -> dict[str, Any]:
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Student")
    note = db.scalar(select(MealSubscription.dietary_note).where(MealSubscription.student_id == student_id).order_by(MealSubscription.starts_on.desc()).limit(1))
    return {"id": student.id, "name": student.full_name, "balance_paise": balance(db, student_id), "dietary_note": note or "",
            "recent": [row_dict(s) | {"item": n} for s, n in db.execute(select(CanteenSale, CanteenItem.name).outerjoin(CanteenItem, CanteenItem.id == CanteenSale.item_id).where(CanteenSale.student_id == student_id).order_by(CanteenSale.created_at.desc()).limit(20))]}


@router.post("/canteen/sales", tags=TAG, status_code=201, dependencies=[require("canteen.write")])
def sell(body: Sale, db: Db, ctx: Member) -> dict[str, Any]:
    if body.paid_by == "balance" and body.student_id is None:
        raise invalid("Choose the student whose balance to use.", student_id="This is required.")
    if body.student_id and db.scalars(select(Student).where(Student.id == body.student_id).with_for_update()).first() is None:
        raise not_found("Student")
    items = {i.id: i for i in db.scalars(select(CanteenItem).where(CanteenItem.id.in_([x.item_id for x in body.lines]), CanteenItem.is_available))}
    if len(items) != len({x.item_id for x in body.lines}):
        raise invalid("An item is not available today.", lines="Not available.")
    total = sum(items[x.item_id].price_paise * x.quantity for x in body.lines)
    if body.paid_by == "balance" and (have := balance(db, body.student_id)) < total:  # type: ignore[arg-type]
        raise conflict(f"The balance is {rupees(have)} and this costs {rupees(total)}.", "low_balance")
    for line in body.lines:
        item = items[line.item_id]
        db.add(CanteenSale(student_id=body.student_id, item_id=item.id, kind="purchase", quantity=line.quantity, amount_paise=-item.price_paise * line.quantity, paid_by=body.paid_by, sold_on=date.today(), recorded_by=ctx.user_id))
        if item.stock_item_id and "inventory" in ctx.features:
            move_stock(db, ctx, item.stock_item_id, "issued", item.stock_per_sale * line.quantity, issued_to="Canteen", note=item.name)
    db.flush()
    audit(db, ctx, "canteen.sale", "canteen_sales", body.student_id, summary=f"Canteen sale of {rupees(total)}")
    return {"total_paise": total, "balance_paise": balance(db, body.student_id) if body.student_id else None}


@router.post("/canteen/top-up", tags=TAG, status_code=201, dependencies=[require("canteen.write")])
def top_up(body: TopUp, db: Db, ctx: Member) -> dict[str, int]:
    if db.scalars(select(Student).where(Student.id == body.student_id).with_for_update()).first() is None:
        raise not_found("Student")
    db.add(CanteenSale(student_id=body.student_id, kind="top_up", amount_paise=body.amount_paise, paid_by="balance", sold_on=date.today(), recorded_by=ctx.user_id))
    db.flush()
    audit(db, ctx, "canteen.top_up", "canteen_sales", body.student_id, summary=f"Canteen top-up of {rupees(body.amount_paise)}")
    return {"balance_paise": balance(db, body.student_id)}


@router.post("/canteen/bill", tags=TAG, dependencies=[require("canteen.write", "fees.configure")])
def bill(body: Bill, db: Db, ctx: Member) -> dict[str, int]:
    """Invoices one month of each active meal plan."""
    head, title, issued = fees.head_for(db, "other", "Meals"), f"Meals, {body.month:%B %Y}", 0
    start, end = body.month.replace(day=1), (body.month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for student_id, amount in db.execute(select(MealSubscription.student_id, MealPlan.monthly_paise).join(MealPlan, MealPlan.id == MealSubscription.plan_id).where(
            MealSubscription.starts_on < end, (MealSubscription.ends_on.is_(None)) | (MealSubscription.ends_on >= start))).all():
        if amount and fees.charge(db, ctx, student_id, head, title, amount, body.due_on):
            issued += 1
    audit(db, ctx, "canteen.bill", "fee_invoices", summary=f"Issued {issued} invoices for {title}")
    return {"issued": issued}


def _subscription_rules(db: Session, ctx: Ctx, obj: MealSubscription, values: dict[str, Any]) -> None:
    if obj.ends_on and obj.ends_on < obj.starts_on:
        raise invalid("The plan must end after it starts.", ends_on="Must be later.")
    if db.scalar(select(MealSubscription.id).where(MealSubscription.student_id == obj.student_id, MealSubscription.id != obj.id, (MealSubscription.ends_on.is_(None)) | (MealSubscription.ends_on >= obj.starts_on))):
        raise conflict("This student already has a meal plan for these dates. End it first.")


R, W = "canteen.read", "canteen.write"
register(router, Resource("canteen_items", CanteenItem, "Canteen item", "/canteen/items", R, W, search=("name",), order="name", filters=("kind", "is_available"), columns=("name", "kind", "price_paise", "is_vegetarian", "allergens", "is_available")))
register(router, Resource("canteen_menus", CanteenMenu, "Menu", "/canteen/menus", R, W, order="weekday", columns=("weekday", "meal", "items")))
register(router, Resource("meal_plans", MealPlan, "Meal plan", "/canteen/plans", R, W, order="name", columns=("name", "description", "monthly_paise", "is_active")))
register(router, Resource("meal_subscriptions", MealSubscription, "Meal subscription", "/canteen/subscriptions", R, W, order="-starts_on", before_save=_subscription_rules, columns=("student_id", "plan_id", "starts_on", "ends_on", "dietary_note")))
