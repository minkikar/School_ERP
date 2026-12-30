import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, moment, money, string

Quantity = Numeric(12, 2)


class ItemCategory(TenantEntity):
    __tablename__ = "item_categories"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)


class Item(TenantEntity):
    """``on_hand`` changes only through stock movements, never by editing the item."""

    __tablename__ = "items"
    __table_args__ = (UniqueConstraint("tenant_id", "code"), CheckConstraint("on_hand >= 0", name="stock_not_negative"))

    code: Mapped[str] = string(30)
    name: Mapped[str] = string(160)
    category_id: Mapped[uuid.UUID | None] = fk("item_categories", null=True)
    unit: Mapped[str] = choice("piece", "box", "pack", "kg", "litre", "metre", "set", "ream", default="piece")
    on_hand: Mapped[Decimal] = mapped_column(Quantity, default=Decimal(0), info={"readonly": True})
    reorder_level: Mapped[Decimal] = mapped_column(Quantity, default=Decimal(0))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Supplier(TenantEntity):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(160)
    contact_person: Mapped[str] = string(120, default="")
    phone: Mapped[str] = string(20, default="", kind="phone")
    email: Mapped[str | None] = string(254, null=True, kind="email")
    address: Mapped[str] = string(300, default="")
    gstin: Mapped[str | None] = string(20, null=True, label="GSTIN")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class PurchaseRequest(TenantEntity):
    __tablename__ = "purchase_requests"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    number: Mapped[str] = string(30, readonly=True)
    item_id: Mapped[uuid.UUID] = fk("items")
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    needed_by: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str] = string(300, default="")
    status: Mapped[str] = choice("pending", "approved", "rejected", "ordered", default="pending", index=True)
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class PurchaseOrder(TenantEntity):
    __tablename__ = "purchase_orders"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    number: Mapped[str] = string(30)
    supplier_id: Mapped[uuid.UUID] = fk("suppliers")
    ordered_on: Mapped[dt.date] = mapped_column(Date)
    expected_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = choice("draft", "ordered", "partially_received", "received", "cancelled", default="draft", index=True)
    total_paise: Mapped[int] = money()
    note: Mapped[str] = string(300, default="")


class PurchaseOrderLine(TenantEntity):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (UniqueConstraint("order_id", "item_id"),
                      CheckConstraint("received >= 0 AND received <= quantity", name="received_within_order"))

    order_id: Mapped[uuid.UUID] = fk("purchase_orders", ondelete="CASCADE")
    item_id: Mapped[uuid.UUID] = fk("items")
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    received: Mapped[Decimal] = mapped_column(Quantity, default=Decimal(0))
    unit_paise: Mapped[int] = money()


class StockMovement(TenantEntity):
    __tablename__ = "stock_movements"

    item_id: Mapped[uuid.UUID] = fk("items")
    kind: Mapped[str] = choice("received", "issued", "returned", "adjusted", "damaged")
    quantity: Mapped[Decimal] = mapped_column(Quantity)  # signed: issues are negative
    balance: Mapped[Decimal] = mapped_column(Quantity)
    moved_on: Mapped[dt.date] = mapped_column(Date, index=True)
    issued_to: Mapped[str] = string(160, default="")
    note: Mapped[str] = string(240, default="")
    order_id: Mapped[uuid.UUID | None] = fk("purchase_orders", null=True)
    created_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class Asset(TenantEntity):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("tenant_id", "tag"),)

    tag: Mapped[str] = string(30, label="Asset tag")
    name: Mapped[str] = string(160)
    category_id: Mapped[uuid.UUID | None] = fk("item_categories", null=True)
    room_id: Mapped[uuid.UUID | None] = fk("rooms", null=True, label="Location")
    serial_no: Mapped[str] = string(80, default="", label="Serial number")
    purchased_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    cost_paise: Mapped[int] = money(label="Cost")
    warranty_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    custodian_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    status: Mapped[str] = choice("in_use", "in_store", "under_repair", "disposed", default="in_use", index=True)


class AssetService(TenantEntity):
    __tablename__ = "asset_services"

    asset_id: Mapped[uuid.UUID] = fk("assets", ondelete="CASCADE")
    serviced_on: Mapped[dt.date] = mapped_column(Date)
    details: Mapped[str] = string(300)
    cost_paise: Mapped[int] = money(label="Cost")
    next_due_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[dt.datetime | None] = moment()
