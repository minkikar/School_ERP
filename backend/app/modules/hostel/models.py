import datetime as dt
import uuid

from sqlalchemy import Boolean, Date, Index, Integer, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, moment, money, string


class Hostel(TenantEntity):
    __tablename__ = "hostels"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)
    kind: Mapped[str] = choice("girls", "boys", "mixed", default="boys")
    warden_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    monthly_fee_paise: Mapped[int] = money(label="Monthly fee")


class HostelRoom(TenantEntity):
    __tablename__ = "hostel_rooms"
    __table_args__ = (UniqueConstraint("hostel_id", "name"),)

    hostel_id: Mapped[uuid.UUID] = fk("hostels", ondelete="CASCADE")
    name: Mapped[str] = string(30)
    floor: Mapped[int] = mapped_column(Integer, default=0)


class HostelBed(TenantEntity):
    __tablename__ = "hostel_beds"
    __table_args__ = (UniqueConstraint("room_id", "name"),)

    room_id: Mapped[uuid.UUID] = fk("hostel_rooms", ondelete="CASCADE")
    name: Mapped[str] = string(20)
    is_usable: Mapped[bool] = mapped_column(Boolean, default=True)


class HostelAllocation(TenantEntity):
    __tablename__ = "hostel_allocations"
    __table_args__ = (
        Index("uq_hostel_bed_open", "bed_id", unique=True, postgresql_where=text("ended_on IS NULL")),
        Index("uq_hostel_student_open", "student_id", unique=True, postgresql_where=text("ended_on IS NULL")),
    )

    student_id: Mapped[uuid.UUID] = fk("students")
    bed_id: Mapped[uuid.UUID] = fk("hostel_beds")
    started_on: Mapped[dt.date] = mapped_column(Date)
    ended_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = string(200, default="")


class HostelAttendance(TenantEntity):
    __tablename__ = "hostel_attendance"
    __table_args__ = (UniqueConstraint("student_id", "date"),)

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    hostel_id: Mapped[uuid.UUID] = fk("hostels", ondelete="CASCADE")
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    status: Mapped[str] = choice("present", "absent", "on_leave", default="present")
    marked_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class HostelLeave(TenantEntity):
    __tablename__ = "hostel_leaves"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    leaves_at: Mapped[dt.datetime] = moment(null=False, label="Leaves at")
    returns_at: Mapped[dt.datetime] = moment(null=False, label="Returns at")
    destination: Mapped[str] = string(200)
    escort: Mapped[str] = string(160, default="", label="Travelling with")
    status: Mapped[str] = choice("pending", "approved", "rejected", "out", "returned", default="pending", index=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class HostelVisitor(TenantEntity):
    __tablename__ = "hostel_visitors"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    visitor_name: Mapped[str] = string(160)
    relation: Mapped[str] = string(60, default="")
    phone: Mapped[str] = string(20, default="", kind="phone")
    arrived_at: Mapped[dt.datetime] = moment(null=False)
    left_at: Mapped[dt.datetime | None] = moment()


class MessMenu(TenantEntity):
    __tablename__ = "mess_menus"
    __table_args__ = (UniqueConstraint("hostel_id", "weekday", "meal"),)

    hostel_id: Mapped[uuid.UUID] = fk("hostels", ondelete="CASCADE")
    weekday: Mapped[int] = mapped_column(Integer, info={"kind": "weekday"})
    meal: Mapped[str] = choice("breakfast", "lunch", "snacks", "dinner")
    items: Mapped[str] = string(300)
