import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import Boolean, Date, Index, Integer, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, money, string


class CanteenItem(TenantEntity):
    __tablename__ = "canteen_items"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(100)
    kind: Mapped[str] = choice("meal", "snack", "drink", default="snack")
    price_paise: Mapped[int] = money(label="Price")
    is_vegetarian: Mapped[bool] = mapped_column(Boolean, default=True)
    allergens: Mapped[str] = string(160, default="")
    # When set, each sale takes this much from inventory stock.
    stock_item_id: Mapped[uuid.UUID | None] = fk("items", null=True, label="Stock item")
    stock_per_sale: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal(1))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)


class CanteenMenu(TenantEntity):
    __tablename__ = "canteen_menus"
    __table_args__ = (UniqueConstraint("tenant_id", "weekday", "meal"),)

    weekday: Mapped[int] = mapped_column(Integer, info={"kind": "weekday"})
    meal: Mapped[str] = choice("breakfast", "lunch", "snacks")
    items: Mapped[str] = string(300)


class MealPlan(TenantEntity):
    __tablename__ = "meal_plans"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)
    description: Mapped[str] = string(240, default="")
    monthly_paise: Mapped[int] = money(label="Monthly price")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class MealSubscription(TenantEntity):
    __tablename__ = "meal_subscriptions"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    plan_id: Mapped[uuid.UUID] = fk("meal_plans")
    starts_on: Mapped[dt.date] = mapped_column(Date)
    ends_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    dietary_note: Mapped[str] = string(200, default="")


class CanteenSale(TenantEntity):
    """Prepaid balance movements. A top-up is positive, a purchase negative."""

    __tablename__ = "canteen_sales"
    __table_args__ = (Index("ix_canteen_sales_student", "tenant_id", "student_id", "sold_on"),)

    student_id: Mapped[uuid.UUID | None] = fk("students", null=True, index=False)
    item_id: Mapped[uuid.UUID | None] = fk("canteen_items", null=True)
    kind: Mapped[str] = choice("top_up", "purchase", "refund")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    amount_paise: Mapped[int] = money()
    paid_by: Mapped[str] = choice("balance", "cash", default="balance")
    sold_on: Mapped[dt.date] = mapped_column(Date, index=True)
    recorded_by: Mapped[uuid.UUID | None] = fk("users", null=True)
