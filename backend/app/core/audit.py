import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.context import Ctx

# Values that must never be copied into the log.
SECRET_FIELDS = {"password_hash", "refresh_hash", "token_hash", "notes_confidential", "medical_notes"}


def plain(value: Any) -> Any:
    if isinstance(value, uuid.UUID | datetime | date):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    return value


def changes_of(obj: Any) -> dict[str, list[Any]]:
    """Unsaved changes on an ORM object as {field: [before, after]}."""
    changed: dict[str, list[Any]] = {}
    for attr in inspect(obj).attrs:
        history = attr.history
        if not history.has_changes() or attr.key == "updated_at":
            continue
        if attr.key in SECRET_FIELDS:
            changed[attr.key] = ["(hidden)", "(hidden)"]
            continue
        before = plain(history.deleted[0]) if history.deleted else None
        after = plain(history.added[0]) if history.added else None
        if before != after:
            changed[attr.key] = [before, after]
    return changed


def audit(db: Session, ctx: Ctx | None, action: str, entity: str, entity_id: uuid.UUID | None = None, *,
          summary: str = "", changes: dict[str, Any] | None = None, tenant_id: uuid.UUID | None = None) -> None:
    from app.modules.identity.models import AuditLog

    db.add(AuditLog(
        tenant_id=tenant_id or (ctx.tenant_id if ctx else db.info.get("tenant_id")),
        user_id=ctx.user_id if ctx else None, actor=ctx.name if ctx else "System", action=action, entity=entity,
        entity_id=entity_id, summary=summary[:300], changes=changes or {}, ip=ctx.ip if ctx else ""))
