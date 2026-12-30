"""Declarative base and column helpers.

Foreign keys are declared with ``fk()`` and turned into constraints by ``finalize()``. Between two
school-owned tables the constraint is (tenant_id, column) -> (tenant_id, id), so the database itself
refuses a row that points at another school's record.
"""

import os
import time
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}


def uuid7() -> uuid.UUID:
    """Time-ordered UUID, which keeps primary-key indexes compact."""
    value = (time.time_ns() // 1_000_000) << 80 | int.from_bytes(os.urandom(10), "big")
    value = value & ~(0xF << 76) | (0x7 << 76)
    value = value & ~(0x3 << 62) | (0x2 << 62)
    return uuid.UUID(int=value)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def fk(target: str, *, null: bool = False, ondelete: str | None = None, index: bool = True, **info: Any) -> Any:
    rule = ondelete or ("SET NULL" if null else "RESTRICT")
    return mapped_column(Uuid, nullable=null, index=index, info={"fk": (target, rule), **info})


def string(size: int = 160, *, null: bool = False, default: str | None = None, unique: bool = False,
           index: bool = False, **info: Any) -> Any:
    return mapped_column(String(size), nullable=null, default=default, unique=unique, index=index, info=info)


def long_text(*, null: bool = True, default: str | None = None, **info: Any) -> Any:
    return mapped_column(Text, nullable=null, default=default, info=info)


def choice(*values: str, default: str | None = None, null: bool = False, index: bool = False, **info: Any) -> Any:
    return mapped_column(String(32), nullable=null, default=default, index=index, info={"choices": values, **info})


def money(*, default: int | None = 0, null: bool = False, **info: Any) -> Any:
    """Whole paise. Rupees are only ever a display format."""
    return mapped_column(BigInteger, nullable=null, default=default, info={"kind": "money", **info})


def json_col(default: Any = dict, *, null: bool = False, **info: Any) -> Any:
    return mapped_column(JSONB, nullable=null, default=default, info={"kind": "json", **info})


def moment(*, null: bool = True, index: bool = False, **info: Any) -> Any:
    return mapped_column(DateTime(timezone=True), nullable=null, index=index, info=info)


class Entity(Base):
    __abstract__ = True

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, sort_order=-20)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=900)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=901)

    def __init__(self, **values: Any) -> None:
        values.setdefault("id", uuid7())
        super().__init__(**values)


class TenantEntity(Entity):
    """A row owned by one school. The session fills in tenant_id; callers never pass it."""

    __abstract__ = True

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False, index=True, sort_order=-19, info={"fk": ("tenants", "CASCADE")})


class SoftDelete:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=902)


def tenant_tables(metadata: MetaData) -> set[str]:
    return {t.name for t in metadata.tables.values() if "tenant_id" in t.c and not t.c.tenant_id.nullable}


def finalize(metadata: MetaData) -> None:
    """Attach the foreign-key and check constraints described by the column helpers."""
    if metadata.info.get("finalized"):
        return
    owned = tenant_tables(metadata)
    needs_pair: set[str] = set()
    for table in metadata.tables.values():
        for column in list(table.columns):
            if choices := column.info.get("choices"):
                listed = ", ".join(f"'{value}'" for value in choices)
                table.append_constraint(CheckConstraint(f"{column.name} IN ({listed})", name=column.name))
            if "fk" not in column.info:
                continue
            target, rule = column.info["fk"]
            name = f"fk_{table.name}_{column.name}"
            late = bool(column.info.get("late"))  # added by ALTER TABLE, to break a circular reference
            if table.name in owned and target in owned:
                needs_pair.add(target)
                paired_rule = f"SET NULL ({column.name})" if rule == "SET NULL" else rule
                table.append_constraint(ForeignKeyConstraint(
                    ["tenant_id", column.name], [f"{target}.tenant_id", f"{target}.id"],
                    name=name, ondelete=paired_rule, use_alter=late))
            else:
                table.append_constraint(ForeignKeyConstraint(
                    [column.name], [f"{target}.id"], name=name, ondelete=rule, use_alter=late))
    for name in needs_pair:
        metadata.tables[name].append_constraint(UniqueConstraint("tenant_id", "id", name=f"uq_{name}_pair"))
    metadata.info["finalized"] = True
