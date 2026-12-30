import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Numeric, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, json_col, moment, string

Marks = Numeric(7, 2)


class Exam(TenantEntity):
    """draft -> scheduled -> marks_entry -> review -> approved -> published. See exams/service.py."""

    __tablename__ = "exams"
    __table_args__ = (UniqueConstraint("academic_year_id", "name"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    name: Mapped[str] = string(120)
    kind: Mapped[str] = choice("unit_test", "periodic", "term", "pre_board", "annual", default="term")
    weight: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(100),
                                            info={"label": "Weight in the annual result (%)"})
    starts_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = choice("draft", "scheduled", "marks_entry", "review", "approved", "published",
                                 default="draft", index=True)
    instructions: Mapped[str] = string(1000, default="")
    approved_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    approved_at: Mapped[dt.datetime | None] = moment()
    published_at: Mapped[dt.datetime | None] = moment()


class ExamPaper(TenantEntity):
    """One subject for one class. The marks split is copied in, so later policy changes don't alter it."""

    __tablename__ = "exam_papers"
    __table_args__ = (UniqueConstraint("exam_id", "class_id", "subject_id"),)

    exam_id: Mapped[uuid.UUID] = fk("exams", ondelete="CASCADE")
    class_id: Mapped[uuid.UUID] = fk("classes")
    subject_id: Mapped[uuid.UUID] = fk("subjects")
    components: Mapped[list[dict[str, Any]]] = json_col(list)
    max_marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(100))
    date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    starts_at: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    minutes: Mapped[int] = mapped_column(Integer, default=180)
    room_id: Mapped[uuid.UUID | None] = fk("rooms", null=True)


class PaperSection(TenantEntity):
    """Marks-entry progress for one section's copy of a paper."""

    __tablename__ = "paper_sections"
    __table_args__ = (UniqueConstraint("paper_id", "section_id"),)

    paper_id: Mapped[uuid.UUID] = fk("exam_papers", ondelete="CASCADE")
    section_id: Mapped[uuid.UUID] = fk("sections")
    evaluator_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    status: Mapped[str] = choice("pending", "in_progress", "submitted", "verified", "returned", default="pending", index=True)
    submitted_at: Mapped[dt.datetime | None] = moment()
    verified_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    remarks: Mapped[str] = string(300, default="")


class MarkEntry(TenantEntity):
    __tablename__ = "mark_entries"
    __table_args__ = (UniqueConstraint("paper_id", "student_id"),)

    paper_id: Mapped[uuid.UUID] = fk("exam_papers", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    section_id: Mapped[uuid.UUID] = fk("sections")
    # {"TH": 61.5, "IA": 18}
    marks: Mapped[dict[str, Any]] = json_col()
    total: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    state: Mapped[str] = choice("scored", "absent", "medical", "exempt", default="scored")
    entered_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class ExamResult(TenantEntity):
    __tablename__ = "exam_results"
    __table_args__ = (UniqueConstraint("exam_id", "student_id"),)

    exam_id: Mapped[uuid.UUID] = fk("exams", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    class_id: Mapped[uuid.UUID] = fk("classes")
    section_id: Mapped[uuid.UUID] = fk("sections")
    total: Mapped[Decimal] = mapped_column(Marks, default=Decimal(0))
    max_marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(0))
    percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(0))
    grade: Mapped[str] = string(12, default="")
    outcome: Mapped[str] = choice("pass", "compartment", "fail", "incomplete", default="incomplete")
    section_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Per subject: marks, maximum, grade and whether it was passed. Frozen when results are published.
    subjects: Mapped[list[dict[str, Any]]] = json_col(list)
    remarks: Mapped[str] = string(400, default="")


class CoScholasticGrade(TenantEntity):
    __tablename__ = "co_scholastic_grades"
    __table_args__ = (UniqueConstraint("academic_year_id", "term", "student_id", "area"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years", ondelete="CASCADE")
    term: Mapped[str] = string(40, default="Annual")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    area: Mapped[str] = string(80)
    grade: Mapped[str] = string(6)
    entered_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class Revaluation(TenantEntity):
    __tablename__ = "revaluations"

    paper_id: Mapped[uuid.UUID] = fk("exam_papers", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    reason: Mapped[str] = string(400)
    status: Mapped[str] = choice("requested", "accepted", "completed", "rejected", default="requested", index=True)
    old_total: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    new_total: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    response: Mapped[str] = string(400, default="")
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    handled_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class ReportCard(TenantEntity):
    """The year's combined result as published to the family."""

    __tablename__ = "report_cards"
    __table_args__ = (UniqueConstraint("academic_year_id", "student_id"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    section_id: Mapped[uuid.UUID] = fk("sections")
    data: Mapped[dict[str, Any]] = json_col()
    percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(0))
    grade: Mapped[str] = string(12, default="")
    outcome: Mapped[str] = choice("pass", "compartment", "fail", "incomplete", default="incomplete")
    teacher_remark: Mapped[str] = string(400, default="")
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[dt.datetime | None] = moment()
