import datetime as dt
import uuid
from typing import Any

from sqlalchemy import Boolean, Date, Index, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, json_col, long_text, moment, string


class Announcement(TenantEntity):
    __tablename__ = "announcements"

    title: Mapped[str] = string(200)
    body: Mapped[str] = long_text(null=False)
    category: Mapped[str] = choice("circular", "notice", "homework", "emergency", "event", default="circular")
    # {"audience": ["parents", "students", "staff"], "class_ids": [...], "section_ids": [...]}
    audience: Mapped[dict[str, Any]] = json_col()
    channels: Mapped[list[str]] = json_col(list)
    status: Mapped[str] = choice("draft", "pending", "scheduled", "published", "returned", default="draft", index=True)
    publish_at: Mapped[dt.datetime | None] = moment()
    published_at: Mapped[dt.datetime | None] = moment(index=True)
    author_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    approved_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    review_note: Mapped[str] = string(300, default="")
    recipients: Mapped[int] = mapped_column(Integer, default=0)


class Notification(TenantEntity):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_inbox", "tenant_id", "user_id", "read_at", "created_at"),)

    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE", index=False)
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True, ondelete="CASCADE")
    kind: Mapped[str] = string(40)
    title: Mapped[str] = string(200)
    body: Mapped[str] = string(1000, default="")
    link: Mapped[str] = string(200, default="")
    announcement_id: Mapped[uuid.UUID | None] = fk("announcements", null=True, ondelete="CASCADE")
    read_at: Mapped[dt.datetime | None] = moment()


class Delivery(TenantEntity):
    """One message on one channel. Written in the same transaction as the event that caused it."""

    __tablename__ = "deliveries"
    __table_args__ = (Index("ix_deliveries_queue", "status", "next_attempt_at"),)

    notification_id: Mapped[uuid.UUID | None] = fk("notifications", null=True, ondelete="CASCADE")
    channel: Mapped[str] = choice("email", "sms", "whatsapp", "push")
    recipient: Mapped[str] = string(254)
    subject: Mapped[str] = string(200, default="")
    body: Mapped[str] = long_text(null=False)
    status: Mapped[str] = choice("queued", "sent", "simulated", "failed", default="queued")
    provider: Mapped[str] = string(30, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[dt.datetime | None] = moment()
    sent_at: Mapped[dt.datetime | None] = moment()
    error: Mapped[str] = string(300, default="")


class NotificationPreference(TenantEntity):
    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", "kind"),)

    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE")
    kind: Mapped[str] = string(40)
    channels: Mapped[list[str]] = json_col(list)


class Conversation(TenantEntity):
    """A thread between a family and a member of staff about one child."""

    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("student_id", "guardian_id", "employee_id"),)

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    guardian_id: Mapped[uuid.UUID] = fk("guardians", ondelete="CASCADE")
    employee_id: Mapped[uuid.UUID] = fk("employees", ondelete="CASCADE")
    subject: Mapped[str] = string(160, default="")
    last_message_at: Mapped[dt.datetime | None] = moment(index=True)
    guardian_read_at: Mapped[dt.datetime | None] = moment()
    employee_read_at: Mapped[dt.datetime | None] = moment()


class Message(TenantEntity):
    __tablename__ = "messages"

    conversation_id: Mapped[uuid.UUID] = fk("conversations", ondelete="CASCADE")
    author_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    author_name: Mapped[str] = string(160)
    from_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = long_text(null=False)


class MeetingDay(TenantEntity):
    """A parent-teacher meeting. Slots are created for each teacher and booked by families."""

    __tablename__ = "meeting_days"

    title: Mapped[str] = string(160)
    held_on: Mapped[dt.date] = mapped_column(Date, index=True)
    venue: Mapped[str] = string(160, default="")
    class_ids: Mapped[list[str]] = json_col(list)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)


class MeetingSlot(TenantEntity):
    __tablename__ = "meeting_slots"
    __table_args__ = (UniqueConstraint("employee_id", "starts_at"),)

    meeting_id: Mapped[uuid.UUID] = fk("meeting_days", ondelete="CASCADE")
    employee_id: Mapped[uuid.UUID] = fk("employees", ondelete="CASCADE")
    starts_at: Mapped[dt.datetime] = moment(null=False)
    minutes: Mapped[int] = mapped_column(Integer, default=10)
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    guardian_id: Mapped[uuid.UUID | None] = fk("guardians", null=True)
    booked_at: Mapped[dt.datetime | None] = moment()
    summary: Mapped[str] = string(600, default="")


class Complaint(TenantEntity):
    __tablename__ = "complaints"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    number: Mapped[str] = string(30, readonly=True)
    category: Mapped[str] = choice("academic", "fees", "transport", "hostel", "safety", "facilities", "staff", "other", default="other")
    subject: Mapped[str] = string(200)
    body: Mapped[str] = long_text(null=False)
    raised_by: Mapped[uuid.UUID | None] = fk("users", null=True, readonly=True)
    raised_by_name: Mapped[str] = string(160, default="")
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    assigned_to: Mapped[uuid.UUID | None] = fk("employees", null=True, label="Owner")
    due_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True, index=True)
    status: Mapped[str] = choice("open", "in_progress", "resolved", "closed", default="open", index=True)
    resolution: Mapped[str] = long_text(null=False, default="")
    escalated_at: Mapped[dt.datetime | None] = moment(readonly=True)


class ComplaintUpdate(TenantEntity):
    __tablename__ = "complaint_updates"

    complaint_id: Mapped[uuid.UUID] = fk("complaints", ondelete="CASCADE")
    author_name: Mapped[str] = string(160)
    body: Mapped[str] = long_text(null=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False)
