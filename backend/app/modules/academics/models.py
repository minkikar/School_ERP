import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Index, Integer, Numeric, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Entity, TenantEntity, choice, fk, json_col, long_text, moment, string


class Board(Entity):
    """A board profile offered to every school. Schools copy the rules and may change their copy."""

    __tablename__ = "boards"

    code: Mapped[str] = string(40, unique=True)
    name: Mapped[str] = string(160)
    kind: Mapped[str] = choice("national", "state", "open", "international", default="state")
    state: Mapped[str] = string(80, default="")
    session_start_month: Mapped[int] = mapped_column(Integer, default=4)
    # Each entry: {"key", "name", "classes": [from, to], "rules": {...}}. See academics/rules.py.
    groups: Mapped[list[dict[str, Any]]] = json_col(list)
    evidence: Mapped[str] = choice("official", "secondary", "starter", default="starter")
    source_note: Mapped[str] = string(500, default="")
    source_url: Mapped[str] = string(300, default="")
    reviewed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=100)


class AcademicPolicy(TenantEntity):
    """The school's own copy of the rules for a group of classes."""

    __tablename__ = "academic_policies"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(120)
    board_code: Mapped[str] = string(40, default="custom")
    group_key: Mapped[str] = string(40, default="")
    rules: Mapped[dict[str, Any]] = json_col()
    is_customised: Mapped[bool] = mapped_column(Boolean, default=False)


class AcademicYear(TenantEntity):
    __tablename__ = "academic_years"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        Index("uq_academic_years_current", "tenant_id", unique=True, postgresql_where=text("is_current")),
    )

    name: Mapped[str] = string(20)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)


class SchoolClass(TenantEntity):
    __tablename__ = "classes"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(60)
    level: Mapped[int] = mapped_column(Integer, info={"help": "Order in the school. Nursery is -2, Class 1 is 1."})
    stream: Mapped[str] = string(40, default="")
    policy_id: Mapped[uuid.UUID | None] = fk("academic_policies", null=True)
    next_class_id: Mapped[uuid.UUID | None] = fk("classes", null=True)


class Room(TenantEntity):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(60)
    kind: Mapped[str] = choice("classroom", "laboratory", "library", "hall", "sports", "office", default="classroom")
    capacity: Mapped[int] = mapped_column(Integer, default=40)
    campus_id: Mapped[uuid.UUID | None] = fk("campuses", null=True)


class Section(TenantEntity):
    __tablename__ = "sections"
    __table_args__ = (UniqueConstraint("class_id", "name"),)

    class_id: Mapped[uuid.UUID] = fk("classes")
    name: Mapped[str] = string(20)
    campus_id: Mapped[uuid.UUID | None] = fk("campuses", null=True)
    room_id: Mapped[uuid.UUID | None] = fk("rooms", null=True)
    class_teacher_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    capacity: Mapped[int] = mapped_column(Integer, default=40)
    position: Mapped[int] = mapped_column(Integer, default=0)


class Subject(TenantEntity):
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    code: Mapped[str] = string(20)
    name: Mapped[str] = string(80)
    kind: Mapped[str] = choice("scholastic", "language", "skill", "co_scholastic", default="scholastic")
    color: Mapped[str] = string(9, default="#5B6B62")


class ClassSubject(TenantEntity):
    """A subject as taught in one class, with that class's marks split."""

    __tablename__ = "class_subjects"
    __table_args__ = (UniqueConstraint("class_id", "subject_id"),)

    class_id: Mapped[uuid.UUID] = fk("classes", ondelete="CASCADE")
    subject_id: Mapped[uuid.UUID] = fk("subjects")
    is_optional: Mapped[bool] = mapped_column(Boolean, default=False)
    has_practical: Mapped[bool] = mapped_column(Boolean, default=False)
    is_compulsory_pass: Mapped[bool] = mapped_column(Boolean, default=False)
    # [{"code": "TH", "name": "Theory", "max": 80}]; empty means use the policy's default split.
    components: Mapped[list[dict[str, Any]]] = json_col(list)
    periods_per_week: Mapped[int] = mapped_column(Integer, default=5)
    position: Mapped[int] = mapped_column(Integer, default=0)


class StudentSubject(TenantEntity):
    """Optional subjects a student has chosen for a year."""

    __tablename__ = "student_subjects"
    __table_args__ = (UniqueConstraint("academic_year_id", "student_id", "class_subject_id"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    class_subject_id: Mapped[uuid.UUID] = fk("class_subjects", ondelete="CASCADE")


class TeachingAssignment(TenantEntity):
    __tablename__ = "teaching_assignments"
    __table_args__ = (UniqueConstraint("academic_year_id", "section_id", "subject_id", "employee_id"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    section_id: Mapped[uuid.UUID] = fk("sections", ondelete="CASCADE")
    subject_id: Mapped[uuid.UUID] = fk("subjects")
    employee_id: Mapped[uuid.UUID] = fk("employees")


class CalendarEvent(TenantEntity):
    __tablename__ = "calendar_events"

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    title: Mapped[str] = string(160)
    kind: Mapped[str] = choice("holiday", "vacation", "working_day", "exam", "event", "meeting", default="event")
    starts_on: Mapped[date] = mapped_column(Date, index=True)
    ends_on: Mapped[date] = mapped_column(Date)
    class_id: Mapped[uuid.UUID | None] = fk("classes", null=True, ondelete="CASCADE")
    description: Mapped[str] = long_text(null=False, default="")
    staff_only: Mapped[bool] = mapped_column(Boolean, default=False)


class SyllabusUnit(TenantEntity):
    __tablename__ = "syllabus_units"

    class_subject_id: Mapped[uuid.UUID] = fk("class_subjects", ondelete="CASCADE")
    title: Mapped[str] = string(200)
    term: Mapped[str] = string(40, default="Term 1")
    position: Mapped[int] = mapped_column(Integer, default=0)
    planned_periods: Mapped[int] = mapped_column(Integer, default=8)
    weight: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True, info={"label": "Marks weightage"})
    outcomes: Mapped[str] = long_text(null=False, default="", label="Learning outcomes")


class SyllabusProgress(TenantEntity):
    __tablename__ = "syllabus_progress"
    __table_args__ = (UniqueConstraint("academic_year_id", "section_id", "unit_id"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    section_id: Mapped[uuid.UUID] = fk("sections", ondelete="CASCADE")
    unit_id: Mapped[uuid.UUID] = fk("syllabus_units", ondelete="CASCADE")
    status: Mapped[str] = choice("not_started", "in_progress", "completed", default="not_started")
    completed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_by: Mapped[uuid.UUID | None] = fk("employees", null=True)


class LessonPlan(TenantEntity):
    __tablename__ = "lesson_plans"

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    employee_id: Mapped[uuid.UUID] = fk("employees", label="Teacher")
    section_id: Mapped[uuid.UUID] = fk("sections", ondelete="CASCADE")
    subject_id: Mapped[uuid.UUID] = fk("subjects")
    unit_id: Mapped[uuid.UUID | None] = fk("syllabus_units", null=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    title: Mapped[str] = string(200)
    objectives: Mapped[str] = long_text(null=False, default="")
    activities: Mapped[str] = long_text(null=False, default="")
    resources: Mapped[str] = long_text(null=False, default="")
    assessment: Mapped[str] = long_text(null=False, default="")
    status: Mapped[str] = choice("draft", "submitted", "approved", "returned", default="draft", index=True)
    review_note: Mapped[str] = string(400, default="")
    reviewed_at: Mapped[datetime | None] = moment()
