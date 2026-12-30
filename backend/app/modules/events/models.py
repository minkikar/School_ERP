import datetime as dt
import uuid

from sqlalchemy import Boolean, Date, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, long_text, moment, string


class SchoolEvent(TenantEntity):
    __tablename__ = "school_events"

    title: Mapped[str] = string(160)
    kind: Mapped[str] = choice("cultural", "sports", "competition", "celebration", "trip", "workshop", default="cultural")
    description: Mapped[str] = long_text(null=False, default="")
    venue: Mapped[str] = string(160, default="")
    starts_at: Mapped[dt.datetime] = moment(null=False, index=True)
    ends_at: Mapped[dt.datetime] = moment(null=False)
    coordinator_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    needs_consent: Mapped[bool] = mapped_column(Boolean, default=False, info={"label": "Parent consent needed"})
    registration_open: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = choice("draft", "published", "completed", "cancelled", default="draft", index=True)


class EventRegistration(TenantEntity):
    __tablename__ = "event_registrations"
    __table_args__ = (UniqueConstraint("event_id", "student_id"),)

    event_id: Mapped[uuid.UUID] = fk("school_events", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    status: Mapped[str] = choice("registered", "attended", "absent", "withdrawn", default="registered")
    consent_by: Mapped[uuid.UUID | None] = fk("guardians", null=True)
    position: Mapped[str] = string(60, default="", label="Result or position")


class Achievement(TenantEntity):
    __tablename__ = "achievements"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    title: Mapped[str] = string(200)
    category: Mapped[str] = choice("academic", "sports", "arts", "community", "other", default="academic")
    level: Mapped[str] = choice("school", "district", "state", "national", "international", default="school")
    awarded_on: Mapped[dt.date] = mapped_column(Date)
    event_id: Mapped[uuid.UUID | None] = fk("school_events", null=True)
    details: Mapped[str] = string(300, default="")
