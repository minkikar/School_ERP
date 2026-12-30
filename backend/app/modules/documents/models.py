import datetime as dt
import uuid
from typing import Any

from sqlalchemy import Date, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, json_col, string


class Certificate(TenantEntity):
    """An issued certificate. The data is frozen at issue; corrections revoke it and issue a new one."""

    __tablename__ = "certificates"
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    kind: Mapped[str] = choice("transfer", "bonafide", "character", "participation", "course_completion", "experience", index=True)
    number: Mapped[str] = string(30)
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    issued_on: Mapped[dt.date] = mapped_column(Date)
    data: Mapped[dict[str, Any]] = json_col()
    # Printed as a QR code. Anyone holding the paper can check it is genuine.
    verify_code: Mapped[str] = string(24, unique=True)
    status: Mapped[str] = choice("issued", "revoked", default="issued")
    revoke_reason: Mapped[str] = string(240, default="")
    issued_by: Mapped[uuid.UUID | None] = fk("users", null=True)
