import datetime as dt
import uuid

from sqlalchemy import Boolean, Date, Index, Integer, Time, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, moment, string


class Period(TenantEntity):
    __tablename__ = "periods"
    __table_args__ = (UniqueConstraint("tenant_id", "name"), UniqueConstraint("tenant_id", "position"))

    name: Mapped[str] = string(40)
    position: Mapped[int] = mapped_column(Integer)
    starts_at: Mapped[dt.time] = mapped_column(Time)
    ends_at: Mapped[dt.time] = mapped_column(Time)
    is_break: Mapped[bool] = mapped_column(Boolean, default=False)


class Timetable(TenantEntity):
    """A draft or published timetable. Publishing one archives the previous one."""

    __tablename__ = "timetables"
    __table_args__ = (Index("uq_timetables_published", "tenant_id", "academic_year_id", unique=True,
                            postgresql_where=text("status = 'published'")),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    name: Mapped[str] = string(80)
    status: Mapped[str] = choice("draft", "published", "archived", default="draft")
    published_at: Mapped[dt.datetime | None] = moment()
    published_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class TimetableEntry(TenantEntity):
    """The three unique constraints are the clash rules: a section, a teacher and a room can each be in
    one place at a time."""

    __tablename__ = "timetable_entries"
    __table_args__ = (
        UniqueConstraint("timetable_id", "weekday", "period_id", "section_id", name="uq_timetable_section_slot"),
        UniqueConstraint("timetable_id", "weekday", "period_id", "employee_id", name="uq_timetable_teacher_slot"),
        UniqueConstraint("timetable_id", "weekday", "period_id", "room_id", name="uq_timetable_room_slot"),
    )

    timetable_id: Mapped[uuid.UUID] = fk("timetables", ondelete="CASCADE")
    section_id: Mapped[uuid.UUID] = fk("sections", ondelete="CASCADE")
    weekday: Mapped[int] = mapped_column(Integer)  # Monday is 0
    period_id: Mapped[uuid.UUID] = fk("periods")
    subject_id: Mapped[uuid.UUID] = fk("subjects")
    employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    room_id: Mapped[uuid.UUID | None] = fk("rooms", null=True)


class Substitution(TenantEntity):
    __tablename__ = "substitutions"
    __table_args__ = (UniqueConstraint("entry_id", "date"),)

    entry_id: Mapped[uuid.UUID] = fk("timetable_entries", ondelete="CASCADE")
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    absent_employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    substitute_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    note: Mapped[str] = string(200, default="")
