import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict, with_labels
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.sequence import next_number
from app.modules.communication.service import notify, users_with_permission
from app.modules.inventory.models import (
    Asset,
    AssetService,
    Item,
    ItemCategory,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseRequest,
    StockMovement,
    Supplier,
)

router = APIRouter()
TAG = ["Inventory"]
describe(ItemCategory, lambda t: t.name, ("name",))
describe(Item, lambda t: t.name, ("name", "code"), "inventory.read")
describe(Supplier, lambda t: t.name, ("name",), "inventory.read")
describe(Asset, lambda t: t.name + " (" + t.tag + ")", ("name", "tag"), "inventory.read")
describe(PurchaseOrder, lambda t: t.number, ("number",), "inventory.read")
Quantity = Annotated[Decimal, Field(gt=0, le=1_000_000, decimal_places=2)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Movement(Body):
    item_id: uuid.UUID
    kind: Literal["received", "issued", "returned", "adjusted", "damaged"]
    quantity: Annotated[Decimal, Field(ge=-1_000_000, le=1_000_000, decimal_places=2)]
    issued_to: Annotated[str, Field(max_length=160)] = ""
    note: Annotated[str, Field(max_length=240)] = ""


class OrderLine(Body):
    item_id: uuid.UUID
    quantity: Quantity
    unit_paise: Annotated[int, Field(ge=0, le=1_000_000_000)]


class OrderBody(Body):
    supplier_id: uuid.UUID
    expected_on: date | None = None
    note: Annotated[str, Field(max_length=300)] = ""
    lines: Annotated[list[OrderLine], Field(min_length=1, max_length=100)]


class Received(Body):
    lines: Annotated[dict[uuid.UUID, Quantity], Field(min_length=1)]


class Decision(Body):
    approve: bool


def move_stock(db: Session, ctx: Ctx | None, item_id: uuid.UUID, kind: str, quantity: Decimal, *, issued_to: str = "", note: str = "", order_id: uuid.UUID | None = None) -> StockMovement:
    """The only way stock changes. ``quantity`` is what is added; issues and damage take away."""
    item = db.scalars(select(Item).where(Item.id == item_id).with_for_update()).first()
    if item is None:
        raise not_found("Item")
    change = -abs(quantity) if kind in ("issued", "damaged") else (quantity if kind == "adjusted" else abs(quantity))
    if change == 0:
        raise invalid("Enter a quantity.", quantity="Must not be zero.")
    if item.on_hand + change < 0:
        raise conflict(f"Only {item.on_hand:g} {item.unit} of {item.name} in stock.", "not_enough_stock")
    before = item.on_hand
    item.on_hand += change
    row = StockMovement(item_id=item.id, kind=kind, quantity=change, balance=item.on_hand, moved_on=date.today(), issued_to=issued_to, note=note, order_id=order_id, created_by=ctx.user_id if ctx else None)
    db.add(row)
    db.flush()
    if before > item.reorder_level >= item.on_hand:
        notify(db, users_with_permission(db, "inventory.write"), "general", f"Low stock: {item.name}", f"{item.on_hand:g} {item.unit} left.", "/app/inventory")
    return row


@router.get("/inventory/summary", tags=TAG, dependencies=[require("inventory.read")])
def summary(db: Db) -> dict[str, Any]:
    low = [row_dict(i) for i in db.scalars(select(Item).where(Item.is_active, Item.on_hand <= Item.reorder_level).order_by(Item.on_hand).limit(50))]
    assets = dict(db.execute(select(Asset.status, func.count()).group_by(Asset.status)).tuples().all())
    return {"items": db.scalar(select(func.count(Item.id)).where(Item.is_active)), "low_stock": low, "assets": assets, "asset_value_paise": int(db.scalar(select(func.coalesce(func.sum(Asset.cost_paise), 0)).where(Asset.status != "disposed")) or 0),
            "requests_pending": db.scalar(select(func.count(PurchaseRequest.id)).where(PurchaseRequest.status == "pending")), "orders_open": db.scalar(select(func.count(PurchaseOrder.id)).where(PurchaseOrder.status.in_(("ordered", "partially_received"))))}


@router.post("/inventory/movements", tags=TAG, status_code=201, dependencies=[require("inventory.write")])
def add_movement(body: Movement, db: Db, ctx: Member) -> dict[str, Any]:
    if body.kind == "issued" and not body.issued_to:
        raise invalid("Say who received the items.", issued_to="This is required.")
    row = move_stock(db, ctx, body.item_id, body.kind, body.quantity, issued_to=body.issued_to, note=body.note)
    audit(db, ctx, "inventory.move", "items", body.item_id, summary=f"Stock {body.kind}: {row.quantity:g}, balance {row.balance:g}")
    return row_dict(row)


@router.post("/inventory/requests/{request_id}/decide", tags=TAG, dependencies=[require("inventory.approve")])
def decide_request(request_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.scalars(select(PurchaseRequest).where(PurchaseRequest.id == request_id).with_for_update()).first()
    if row is None or row.status != "pending":
        raise conflict("This request has already been decided.")
    if row.requested_by == ctx.user_id:
        raise forbidden("Someone else must approve your request.")
    row.status, row.decided_by = "approved" if body.approve else "rejected", ctx.user_id
    notify(db, [row.requested_by], "general", f"Purchase request {row.number} was {row.status}", "", "/app/inventory/requests")
    audit(db, ctx, "inventory.request", "purchase_requests", row.id, summary=f"{row.number} {row.status}")
    db.flush()
    return row_dict(row)


@router.get("/inventory/orders", tags=TAG, dependencies=[require("inventory.read")])
def orders(db: Db) -> list[dict[str, Any]]:
    lines: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for line, name, unit in db.execute(select(PurchaseOrderLine, Item.name, Item.unit).join(Item, Item.id == PurchaseOrderLine.item_id)):
        lines.setdefault(line.order_id, []).append(row_dict(line) | {"item": name, "unit": unit})
    rows = with_labels(db, PurchaseOrder, [row_dict(o) for o in db.scalars(select(PurchaseOrder).order_by(PurchaseOrder.ordered_on.desc(), PurchaseOrder.number.desc()).limit(200))])
    return [r | {"lines": lines.get(uuid.UUID(r["id"]), [])} for r in rows]


@router.post("/inventory/orders", tags=TAG, status_code=201, dependencies=[require("inventory.write")])
def create_order(body: OrderBody, db: Db, ctx: Member) -> dict[str, Any]:
    if db.get(Supplier, body.supplier_id) is None:
        raise invalid("Choose a supplier.", supplier_id="Not found.")
    ids = [x.item_id for x in body.lines]
    if len(set(ids)) != len(ids) or len(set(db.scalars(select(Item.id).where(Item.id.in_(ids))))) != len(ids):
        raise invalid("List each item once.", lines="Unknown or repeated item.")
    order = PurchaseOrder(number=next_number(db, "purchase_order"), supplier_id=body.supplier_id, ordered_on=date.today(), expected_on=body.expected_on, note=body.note, status="ordered",
                          total_paise=int(sum(x.quantity * x.unit_paise for x in body.lines)))
    db.add(order)
    db.flush()
    db.add_all(PurchaseOrderLine(order_id=order.id, **x.model_dump()) for x in body.lines)
    for request in db.scalars(select(PurchaseRequest).where(PurchaseRequest.item_id.in_(ids), PurchaseRequest.status == "approved")):
        request.status = "ordered"
    db.flush()
    audit(db, ctx, "inventory.order", "purchase_orders", order.id, summary=f"Ordered {len(ids)} items, {order.number}")
    return row_dict(order)


@router.post("/inventory/orders/{order_id}/receive", tags=TAG, dependencies=[require("inventory.write")])
def receive(order_id: uuid.UUID, body: Received, db: Db, ctx: Member) -> dict[str, Any]:
    order = db.scalars(select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update()).first()
    if order is None or order.status not in ("ordered", "partially_received"):
        raise conflict("This order is not waiting for delivery.")
    lines = {x.id: x for x in db.scalars(select(PurchaseOrderLine).where(PurchaseOrderLine.order_id == order_id))}
    for line_id, quantity in body.lines.items():
        line = lines.get(line_id)
        if line is None or line.received + quantity > line.quantity:
            raise invalid("You can't receive more than was ordered.", lines="More than ordered.")
        line.received += quantity
        move_stock(db, ctx, line.item_id, "received", quantity, note=order.number, order_id=order.id)
    order.status = "received" if all(x.received == x.quantity for x in lines.values()) else "partially_received"
    audit(db, ctx, "inventory.receive", "purchase_orders", order.id, summary=f"Received goods for {order.number}")
    db.flush()
    return row_dict(order)


@router.post("/inventory/orders/{order_id}/cancel", tags=TAG, dependencies=[require("inventory.write")])
def cancel_order(order_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    order = db.scalars(select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update()).first()
    if order is None or order.status != "ordered":
        raise conflict("Only an order with nothing received can be cancelled.")
    order.status = "cancelled"
    audit(db, ctx, "inventory.order_cancel", "purchase_orders", order.id, summary=f"Cancelled {order.number}")
    db.flush()
    return row_dict(order)


def _request_rules(db: Session, ctx: Ctx, obj: PurchaseRequest, values: dict[str, Any]) -> None:
    if obj.status not in (None, "pending"):
        raise conflict("This request has already been decided.")
    if obj.quantity <= 0:
        raise invalid("Enter a quantity.", quantity="Must be more than zero.")
    if not obj.number:
        obj.number, obj.requested_by = next_number(db, "purchase_request"), ctx.user_id
        notify(db, users_with_permission(db, "inventory.approve"), "approval", f"Purchase request {obj.number}", obj.reason, "/app/inventory/requests")


def _item_delete(db: Session, ctx: Ctx, obj: Item) -> None:
    if db.scalar(select(StockMovement.id).where(StockMovement.item_id == obj.id).limit(1)):
        raise conflict("This item has a stock history. Mark it as inactive instead.")


R, W = "inventory.read", "inventory.write"
register(router, Resource("items", Item, "Item", "/inventory/items", R, W, search=("name", "code"), order="name", filters=("is_active",), before_delete=_item_delete, columns=("code", "name", "category_id", "on_hand", "unit", "reorder_level")))
register(router, Resource("item_categories", ItemCategory, "Item category", "/inventory/categories", R, W, plural="Item categories", order="name", columns=("name",)))
register(router, Resource("suppliers", Supplier, "Supplier", "/inventory/suppliers", R, W, search=("name", "phone"), order="name", columns=("name", "contact_person", "phone", "gstin", "is_active")))
register(router, Resource("purchase_requests", PurchaseRequest, "Purchase request", "/inventory/requests", R, W, search=("number",), filters=("status",), readonly=("status", "requested_by", "decided_by"), before_save=_request_rules,
                          actions=frozenset({"create", "update", "delete"}), columns=("number", "item_id", "quantity", "needed_by", "reason", "status")))
register(router, Resource("stock_movements", StockMovement, "Stock movement", "/inventory/movements", R, None, order="-created_at", filters=("kind",), columns=("moved_on", "item_id", "kind", "quantity", "balance", "issued_to")))
register(router, Resource("assets", Asset, "Asset", "/inventory/assets", R, W, search=("name", "tag", "serial_no"), order="tag", filters=("status",), columns=("tag", "name", "category_id", "room_id", "custodian_id", "status")))
register(router, Resource("asset_services", AssetService, "Asset service", "/inventory/asset-services", R, W, order="-serviced_on", columns=("asset_id", "serviced_on", "details", "cost_paise", "next_due_on")))
