import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Entity, TenantEntity, choice, fk, json_col, long_text, moment, string


class User(Entity):
    """One person's sign-in. The same person can belong to several schools through memberships."""

    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_email_lower", text("lower(email)"), unique=True, postgresql_where=text("email IS NOT NULL")),
    )

    full_name: Mapped[str] = string(160)
    email: Mapped[str | None] = string(254, null=True)
    username: Mapped[str | None] = string(120, null=True, unique=True)
    phone: Mapped[str | None] = string(20, null=True, index=True)
    password_hash: Mapped[str | None] = string(200, null=True)
    platform_role: Mapped[str | None] = choice("owner", "support", "finance", null=True)
    status: Mapped[str] = choice("invited", "active", "disabled", default="active")
    email_verified_at: Mapped[datetime | None] = moment()
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = moment()
    locale: Mapped[str] = string(10, default="en-IN")


class AuthSession(Entity):
    __tablename__ = "auth_sessions"

    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE")
    membership_id: Mapped[uuid.UUID | None] = fk("memberships", null=True)
    refresh_hash: Mapped[str] = string(64)
    previous_hash: Mapped[str | None] = string(64, null=True)
    rotated_at: Mapped[datetime | None] = moment()
    last_used_at: Mapped[datetime | None] = moment()
    expires_at: Mapped[datetime] = moment(null=False)
    revoked_at: Mapped[datetime | None] = moment()
    revoke_reason: Mapped[str | None] = string(40, null=True)
    user_agent: Mapped[str] = string(300, default="")
    ip: Mapped[str] = string(64, default="")


class AuthToken(Entity):
    """Single-use links for email verification, password reset and invitations. Only the hash is stored."""

    __tablename__ = "auth_tokens"

    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE")
    membership_id: Mapped[uuid.UUID | None] = fk("memberships", null=True, ondelete="CASCADE")
    kind: Mapped[str] = choice("verify_email", "reset_password", "invite")
    token_hash: Mapped[str] = string(64, unique=True)
    expires_at: Mapped[datetime] = moment(null=False)
    used_at: Mapped[datetime | None] = moment()


class Membership(TenantEntity):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)

    user_id: Mapped[uuid.UUID] = fk("users", ondelete="CASCADE")
    status: Mapped[str] = choice("invited", "active", "suspended", default="active")


class Role(TenantEntity):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    code: Mapped[str] = string(60)
    name: Mapped[str] = string(80)
    description: Mapped[str] = string(240, default="")
    portal: Mapped[str] = string(30, default="staff")
    scope: Mapped[str] = choice("school", "assigned", "family", default="school")
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)


class RolePermission(TenantEntity):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission"),)

    role_id: Mapped[uuid.UUID] = fk("roles", ondelete="CASCADE")
    permission: Mapped[str] = string(60)


class MembershipRole(TenantEntity):
    __tablename__ = "membership_roles"
    __table_args__ = (UniqueConstraint("membership_id", "role_id"),)

    membership_id: Mapped[uuid.UUID] = fk("memberships", ondelete="CASCADE")
    role_id: Mapped[uuid.UUID] = fk("roles", ondelete="CASCADE")


class AuditLog(Entity):
    """Append-only: the application's database role has no UPDATE or DELETE on this table."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_tenant_time", "tenant_id", "created_at"),
                      Index("ix_audit_logs_record", "entity", "entity_id"))

    tenant_id: Mapped[uuid.UUID | None] = fk("tenants", null=True, ondelete="CASCADE", index=False)
    user_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    actor: Mapped[str] = string(160, default="System")
    action: Mapped[str] = string(60, index=True)
    entity: Mapped[str] = string(60)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    summary: Mapped[str] = string(300, default="")
    changes: Mapped[dict[str, Any]] = json_col()
    ip: Mapped[str] = string(64, default="")


class ConsentRecord(TenantEntity):
    __tablename__ = "consent_records"

    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    guardian_id: Mapped[uuid.UUID | None] = fk("guardians", null=True)
    purpose: Mapped[str] = choice("admission_and_education", "photographs", "transport_tracking", "apaar",
                                  "third_party_messages")
    notice_version: Mapped[str] = string(20, default="1.0")
    given: Mapped[bool] = mapped_column(Boolean, default=True)
    method: Mapped[str] = choice("signed_form", "portal", "in_person", default="signed_form")
    recorded_on: Mapped[datetime] = moment(null=False)
    withdrawn_at: Mapped[datetime | None] = moment()


class DataRequest(TenantEntity):
    __tablename__ = "data_requests"

    kind: Mapped[str] = choice("access", "correction", "erasure", "withdraw_consent")
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    requester_name: Mapped[str] = string(160)
    details: Mapped[str] = long_text(null=False, default="")
    status: Mapped[str] = choice("open", "in_progress", "completed", "declined", default="open", index=True)
    due_on: Mapped[datetime] = moment(null=False)
    response: Mapped[str | None] = long_text()
    closed_at: Mapped[datetime | None] = moment()
