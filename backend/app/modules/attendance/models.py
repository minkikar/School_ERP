import datetime as dt
import uuid

from sqlalchemy import Date, Index, Integer, Time, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, moment, string

MARKS = ("present", "absent", "late", "half_day", "leave")


class AttendanceSession(TenantEntity):
    """One roll call: a section on a date, for the whole day or for one period."""

    __tablename__ = "attendance_sessions"
    __table_args__ = (
        Index("uq_attendance_daily", "section_id", "date", unique=True, postgresql_where=text("period_id IS NULL")),
        Index("uq_attendance_period", "section_id", "date", "period_id", unique=True,
              postgresql_where=text("period_id IS NOT NULL")),
        Index("ix_attendance_sessions_day", "tenant_id", "date"),
    )

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    section_id: Mapped[uuid.UUID] = fk("sections")
    date: Mapped[dt.date] = mapped_column(Date)
    period_id: Mapped[uuid.UUID | None] = fk("periods", null=True, ondelete="RESTRICT")
    subject_id: Mapped[uuid.UUID | None] = fk("subjects", null=True)
    marked_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    marked_at: Mapped[dt.datetime] = moment(null=False)
    is_locked: Mapped[bool] = mapped_column(default=False)


class AttendanceRecord(TenantEntity):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id"),
        Index("ix_attendance_records_student", "tenant_id", "student_id", "date"),
        Index("ix_attendance_records_day", "tenant_id", "date", "status"),
    )

    session_id: Mapped[uuid.UUID] = fk("attendance_sessions", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE", index=False)
    date: Mapped[dt.date] = mapped_column(Date)
    is_daily: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = choice(*MARKS, default="present")
    minutes_late: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = string(160, default="")


class AttendanceCorrection(TenantEntity):
    __tablename__ = "attendance_corrections"

    record_id: Mapped[uuid.UUID] = fk("attendance_records", ondelete="CASCADE")
    old_status: Mapped[str] = choice(*MARKS)
    new_status: Mapped[str] = choice(*MARKS)
    reason: Mapped[str] = string(300)
    status: Mapped[str] = choice("pending", "approved", "rejected", default="pending", index=True)
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_at: Mapped[dt.datetime | None] = moment()


class StudentLeave(TenantEntity):
    __tablename__ = "student_leaves"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    from_date: Mapped[dt.date] = mapped_column(Date)
    to_date: Mapped[dt.date] = mapped_column(Date)
    reason: Mapped[str] = string(400)
    status: Mapped[str] = choice("pending", "approved", "rejected", "cancelled", default="pending", index=True)
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_at: Mapped[dt.datetime | None] = moment()
    decision_note: Mapped[str] = string(300, default="")


class StaffAttendance(TenantEntity):
    __tablename__ = "staff_attendance"
    __table_args__ = (UniqueConstraint("employee_id", "date"), Index("ix_staff_attendance_day", "tenant_id", "date"))

    employee_id: Mapped[uuid.UUID] = fk("employees", ondelete="CASCADE")
    date: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = choice(*MARKS, default="present")
    check_in: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    check_out: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    source: Mapped[str] = choice("manual", "device", "leave", default="manual")
    note: Mapped[str] = string(160, default="")
