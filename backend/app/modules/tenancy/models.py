import uuid
from typing import Any

from sqlalchemy import BigInteger, Boolean, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Entity, TenantEntity, choice, fk, json_col, long_text, string


class Tenant(Entity):
    """A school, or a trust running several campuses. The unit of data isolation and of billing."""

    __tablename__ = "tenants"

    name: Mapped[str] = string(160)
    slug: Mapped[str] = string(60, unique=True)
    status: Mapped[str] = choice("pending", "active", "suspended", "cancelled", default="pending", index=True)
    board_code: Mapped[str | None] = string(40, null=True)
    email: Mapped[str] = string(254)
    phone: Mapped[str | None] = string(20, null=True)
    website: Mapped[str | None] = string(200, null=True)
    address: Mapped[str] = string(300, default="")
    city: Mapped[str] = string(80, default="")
    state: Mapped[str] = string(80, default="")
    pincode: Mapped[str] = string(10, default="")
    principal_name: Mapped[str] = string(160, default="")
    affiliation_no: Mapped[str | None] = string(40, null=True)
    udise_code: Mapped[str | None] = string(20, null=True)
    logo_file_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    brand_color: Mapped[str] = string(9, default="#1F4D3F")
    settings: Mapped[dict[str, Any]] = json_col()
    onboarding: Mapped[dict[str, Any]] = json_col()
    notes: Mapped[str | None] = long_text()


class Campus(TenantEntity):
    __tablename__ = "campuses"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    name: Mapped[str] = string(120)
    code: Mapped[str] = string(20)
    address: Mapped[str] = string(300, default="")
    phone: Mapped[str | None] = string(20, null=True)
    is_main: Mapped[bool] = mapped_column(Boolean, default=False)


class NumberSequence(TenantEntity):
    __tablename__ = "number_sequences"
    __table_args__ = (UniqueConstraint("tenant_id", "key"),)

    key: Mapped[str] = string(40)
    prefix: Mapped[str] = string(20)
    digits: Mapped[int] = mapped_column(Integer, default=4)
    next_value: Mapped[int] = mapped_column(BigInteger, default=1)


class FileObject(TenantEntity):
    __tablename__ = "files"

    key: Mapped[str] = string(200, unique=True)
    name: Mapped[str] = string(200)
    mime: Mapped[str] = string(120)
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = string(64)
    kind: Mapped[str] = choice("branding", "learning", "submission", "student", "staff", "admission", "notice",
                               "finance", "generated", "exam", index=True)
    uploaded_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class EntityFile(TenantEntity):
    """Attaches a stored file to any record: a birth certificate to a student, a worksheet to a lesson."""

    __tablename__ = "entity_files"
    __table_args__ = (UniqueConstraint("entity", "entity_id", "file_id"),)

    entity: Mapped[str] = string(40, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    file_id: Mapped[uuid.UUID] = fk("files", ondelete="CASCADE")
    label: Mapped[str] = string(120, default="")
    status: Mapped[str] = choice("uploaded", "verified", "rejected", default="uploaded")
    verified_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    remarks: Mapped[str] = string(240, default="")


class BackgroundJob(TenantEntity):
    """Progress of work done by the worker, such as generating a class's report cards."""

    __tablename__ = "background_jobs"

    kind: Mapped[str] = string(60)
    status: Mapped[str] = choice("queued", "running", "done", "failed", default="queued", index=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    params: Mapped[dict[str, Any]] = json_col()
    message: Mapped[str] = string(300, default="")
    file_id: Mapped[uuid.UUID | None] = fk("files", null=True)
    requested_by: Mapped[uuid.UUID | None] = fk("users", null=True)
