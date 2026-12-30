import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, long_text, moment, money, string

SOURCES = ("walk_in", "website", "phone", "referral", "social_media", "newspaper", "event", "other")


class Enquiry(TenantEntity):
    __tablename__ = "enquiries"

    child_name: Mapped[str] = string(160)
    class_id: Mapped[uuid.UUID | None] = fk("classes", null=True, label="Class sought")
    guardian_name: Mapped[str] = string(160)
    phone: Mapped[str] = string(20, index=True, kind="phone")
    email: Mapped[str | None] = string(254, null=True, kind="email")
    source: Mapped[str] = choice(*SOURCES, default="walk_in")
    stage: Mapped[str] = choice("new", "contacted", "visited", "applied", "lost", default="new", index=True)
    assigned_to: Mapped[uuid.UUID | None] = fk("employees", null=True, label="Counsellor")
    follow_up_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str] = long_text(null=False, default="")


class Application(TenantEntity):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    number: Mapped[str] = string(30)
    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    class_id: Mapped[uuid.UUID] = fk("classes", label="Class sought")
    enquiry_id: Mapped[uuid.UUID | None] = fk("enquiries", null=True)
    child_name: Mapped[str] = string(160)
    gender: Mapped[str] = choice("female", "male", "other")
    date_of_birth: Mapped[date] = mapped_column(Date)
    guardian_name: Mapped[str] = string(160)
    guardian_relation: Mapped[str] = choice("mother", "father", "grandparent", "sibling", "guardian", default="mother")
    phone: Mapped[str] = string(20, index=True, kind="phone")
    email: Mapped[str | None] = string(254, null=True, kind="email")
    address: Mapped[str] = string(300, default="")
    city: Mapped[str] = string(80, default="")
    previous_school: Mapped[str] = string(200, default="")
    previous_class: Mapped[str] = string(40, default="")
    is_rte: Mapped[bool] = mapped_column(Boolean, default=False, info={"label": "Applying under RTE"})
    status: Mapped[str] = choice("submitted", "under_review", "documents_pending", "assessment", "approved",
                                 "waitlisted", "rejected", "enrolled", "withdrawn", default="submitted", index=True)
    assessment_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    fee_paise: Mapped[int] = money(label="Application fee")
    fee_reference: Mapped[str] = string(80, default="")
    fee_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    decision_note: Mapped[str] = string(400, default="")
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_at: Mapped[datetime | None] = moment()
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    # Lets a family check progress without an account.
    tracking_hash: Mapped[str | None] = string(64, null=True)


class ApplicationEvent(TenantEntity):
    __tablename__ = "application_events"

    application_id: Mapped[uuid.UUID] = fk("applications", ondelete="CASCADE")
    from_status: Mapped[str] = string(32, default="")
    to_status: Mapped[str] = string(32)
    note: Mapped[str] = string(400, default="")
    actor: Mapped[str] = string(160, default="")
