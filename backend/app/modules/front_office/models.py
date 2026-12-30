import datetime as dt
import uuid

from sqlalchemy import Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, long_text, moment, string


class Visitor(TenantEntity):
    __tablename__ = "visitors"

    full_name: Mapped[str] = string(160)
    phone: Mapped[str] = string(20, kind="phone")
    purpose: Mapped[str] = choice("parent", "admission", "vendor", "interview", "official", "other", default="parent")
    meeting: Mapped[str] = string(160, default="", label="Here to meet")
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    badge_no: Mapped[str] = string(20, default="", label="Badge number")
    vehicle_no: Mapped[str] = string(20, default="", label="Vehicle number")
    arrived_at: Mapped[dt.datetime] = moment(null=False, index=True)
    left_at: Mapped[dt.datetime | None] = moment()


class GatePass(TenantEntity):
    """Permission for a student to leave early. The person collecting must be an approved guardian or be
    named explicitly."""

    __tablename__ = "gate_passes"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    number: Mapped[str] = string(30, readonly=True)
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    reason: Mapped[str] = string(240)
    collected_by: Mapped[str] = string(160, label="Collected by")
    relation: Mapped[str] = string(60, default="")
    phone: Mapped[str] = string(20, default="", kind="phone")
    status: Mapped[str] = choice("issued", "used", "cancelled", default="issued", index=True)
    issued_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    left_at: Mapped[dt.datetime | None] = moment()


class CallLog(TenantEntity):
    __tablename__ = "call_logs"

    caller: Mapped[str] = string(160)
    phone: Mapped[str] = string(20, kind="phone")
    direction: Mapped[str] = choice("incoming", "outgoing", default="incoming")
    subject: Mapped[str] = string(200)
    notes: Mapped[str] = long_text(null=False, default="")
    called_at: Mapped[dt.datetime] = moment(null=False, index=True)
    follow_up_at: Mapped[dt.datetime | None] = moment()
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, info={"label": "Closed"})


class Parcel(TenantEntity):
    __tablename__ = "parcels"

    direction: Mapped[str] = choice("received", "sent", default="received")
    party: Mapped[str] = string(160, label="From or to")
    courier: Mapped[str] = string(80, default="")
    tracking_no: Mapped[str] = string(60, default="", label="Tracking number")
    recipient: Mapped[str] = string(160, default="")
    handled_at: Mapped[dt.datetime] = moment(null=False, index=True)
    collected_at: Mapped[dt.datetime | None] = moment()


class Appointment(TenantEntity):
    __tablename__ = "appointments"

    visitor_name: Mapped[str] = string(160)
    phone: Mapped[str] = string(20, kind="phone")
    employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True, label="With")
    purpose: Mapped[str] = string(240)
    starts_at: Mapped[dt.datetime] = moment(null=False, index=True)
    status: Mapped[str] = choice("booked", "arrived", "done", "missed", "cancelled", default="booked")
