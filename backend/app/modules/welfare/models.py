import datetime as dt
import uuid

from sqlalchemy import Boolean, Date
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, long_text, moment, string


class Incident(TenantEntity):
    __tablename__ = "incidents"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    happened_on: Mapped[dt.date] = mapped_column(Date, index=True)
    category: Mapped[str] = choice("behaviour", "bullying", "damage", "absence", "safety", "positive", default="behaviour")
    severity: Mapped[str] = choice("low", "medium", "high", default="low")
    description: Mapped[str] = long_text(null=False)
    reported_by: Mapped[uuid.UUID | None] = fk("users", null=True, readonly=True)
    status: Mapped[str] = choice("open", "under_review", "closed", default="open", index=True)
    parent_informed_at: Mapped[dt.datetime | None] = moment(readonly=True)


class DisciplinaryAction(TenantEntity):
    __tablename__ = "disciplinary_actions"

    incident_id: Mapped[uuid.UUID] = fk("incidents", ondelete="CASCADE")
    kind: Mapped[str] = choice("counselling", "warning", "detention", "parent_meeting", "suspension", "other", default="warning")
    from_date: Mapped[dt.date] = mapped_column(Date)
    to_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    details: Mapped[str] = string(400, default="")
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True, readonly=True)


class CounsellingSession(TenantEntity):
    """Confidential. Needs counselling.read, which administrators do not hold by default. Families see the
    appointment, never the notes."""

    __tablename__ = "counselling_sessions"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    counsellor_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    scheduled_at: Mapped[dt.datetime] = moment(null=False, index=True)
    reason: Mapped[str] = string(240, default="")
    status: Mapped[str] = choice("scheduled", "completed", "missed", "cancelled", default="scheduled")
    notes_confidential: Mapped[str | None] = long_text(label="Confidential notes")
    follow_up_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    inform_parent: Mapped[bool] = mapped_column(Boolean, default=False, info={"label": "Family may see the appointment"})
