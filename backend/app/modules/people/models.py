import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, Index, Integer, Numeric, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import SoftDelete, TenantEntity, choice, fk, long_text, string

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")


class Student(TenantEntity, SoftDelete):
    """Aadhaar numbers are deliberately not stored. PEN and APAAR cover the official identifiers."""

    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("tenant_id", "admission_no"),
        Index("ix_students_name_search", "full_name", postgresql_using="gin",
              postgresql_ops={"full_name": "gin_trgm_ops"}),
    )

    admission_no: Mapped[str] = string(30, label="Admission number")
    full_name: Mapped[str] = string(160)
    gender: Mapped[str] = choice("female", "male", "other")
    date_of_birth: Mapped[date] = mapped_column(Date)
    admitted_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = choice("active", "transferred", "withdrawn", "alumni", default="active", index=True)
    photo_file_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    blood_group: Mapped[str | None] = choice(*BLOOD_GROUPS, null=True)
    email: Mapped[str | None] = string(254, null=True, kind="email")
    phone: Mapped[str | None] = string(20, null=True, kind="phone")
    address: Mapped[str] = string(300, default="")
    city: Mapped[str] = string(80, default="")
    state: Mapped[str] = string(80, default="")
    pincode: Mapped[str] = string(10, default="")
    nationality: Mapped[str] = string(60, default="Indian")
    mother_tongue: Mapped[str] = string(60, default="")
    previous_school: Mapped[str] = string(200, default="")
    previous_class: Mapped[str] = string(40, default="")
    house: Mapped[str] = string(40, default="")
    pen: Mapped[str | None] = string(20, null=True, label="PEN (UDISE+)")
    apaar_id: Mapped[str | None] = string(20, null=True, label="APAAR ID")
    is_rte: Mapped[bool] = mapped_column(Boolean, default=False, info={"label": "Admitted under RTE"})
    # Shown only with students.sensitive
    social_category: Mapped[str | None] = choice("general", "sc", "st", "obc", "ews", null=True, sensitive=True)
    disability: Mapped[str | None] = string(120, null=True, sensitive=True, label="Disability or special need")
    medical_notes: Mapped[str | None] = long_text(sensitive=True)
    user_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    left_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    leaving_reason: Mapped[str] = string(240, default="")


class Guardian(TenantEntity, SoftDelete):
    __tablename__ = "guardians"

    full_name: Mapped[str] = string(160)
    phone: Mapped[str] = string(20, index=True, kind="phone")
    alternate_phone: Mapped[str | None] = string(20, null=True, kind="phone")
    email: Mapped[str | None] = string(254, null=True, kind="email")
    occupation: Mapped[str] = string(80, default="")
    address: Mapped[str] = string(300, default="")
    language: Mapped[str] = string(30, default="English", label="Preferred language")
    user_id: Mapped[uuid.UUID | None] = fk("users", null=True)


class StudentGuardian(TenantEntity):
    __tablename__ = "student_guardians"
    __table_args__ = (UniqueConstraint("student_id", "guardian_id"),)

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    guardian_id: Mapped[uuid.UUID] = fk("guardians", ondelete="CASCADE")
    relation: Mapped[str] = choice("mother", "father", "grandparent", "sibling", "guardian", default="guardian")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    can_pick_up: Mapped[bool] = mapped_column(Boolean, default=True)
    is_emergency_contact: Mapped[bool] = mapped_column(Boolean, default=True)


class Enrolment(TenantEntity):
    """A student's class for one year. Past rows are never edited, so history survives promotion."""

    __tablename__ = "enrolments"
    __table_args__ = (
        UniqueConstraint("academic_year_id", "student_id"),
        Index("uq_enrolments_roll", "academic_year_id", "section_id", "roll_no", unique=True,
              postgresql_where=text("roll_no IS NOT NULL AND status = 'enrolled'")),
        Index("ix_enrolments_roster", "tenant_id", "academic_year_id", "section_id", "status"),
    )

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    class_id: Mapped[uuid.UUID] = fk("classes")
    section_id: Mapped[uuid.UUID] = fk("sections")
    roll_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = choice("enrolled", "promoted", "retained", "left", "completed", default="enrolled")
    started_on: Mapped[date] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Department(TenantEntity):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)
    head_id: Mapped[uuid.UUID | None] = fk("employees", null=True, label="Head", late=True)


class Designation(TenantEntity):
    __tablename__ = "designations"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)
    is_teaching: Mapped[bool] = mapped_column(Boolean, default=False)


class Employee(TenantEntity, SoftDelete):
    """Bank account numbers are kept to the last four digits; salaries are paid outside Satrika."""

    __tablename__ = "employees"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_no"),)

    employee_no: Mapped[str] = string(30, default="", label="Employee number")
    full_name: Mapped[str] = string(160)
    gender: Mapped[str] = choice("female", "male", "other")
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone: Mapped[str] = string(20, kind="phone")
    email: Mapped[str | None] = string(254, null=True, kind="email")
    address: Mapped[str] = string(300, default="")
    emergency_contact: Mapped[str] = string(160, default="")
    department_id: Mapped[uuid.UUID | None] = fk("departments", null=True)
    designation_id: Mapped[uuid.UUID | None] = fk("designations", null=True)
    is_teaching: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    employment_type: Mapped[str] = choice("permanent", "probation", "contract", "part_time", default="permanent")
    joined_on: Mapped[date] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = choice("active", "on_leave", "left", default="active", index=True)
    qualification: Mapped[str] = string(160, default="")
    experience_years: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal(0))
    max_periods_per_week: Mapped[int] = mapped_column(Integer, default=30)
    bank_name: Mapped[str] = string(80, default="")
    bank_last4: Mapped[str] = string(4, default="", label="Account, last 4 digits")
    photo_file_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    user_id: Mapped[uuid.UUID | None] = fk("users", null=True)


class EmploymentEvent(TenantEntity):
    __tablename__ = "employment_events"

    employee_id: Mapped[uuid.UUID] = fk("employees", ondelete="CASCADE")
    kind: Mapped[str] = choice("joined", "confirmed", "promoted", "transferred", "salary_revised", "left", default="promoted")
    happened_on: Mapped[date] = mapped_column(Date)
    details: Mapped[str] = string(300, default="")
