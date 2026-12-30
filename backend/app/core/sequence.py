from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

# key: (prefix, digits). {yy} becomes the two-digit year in which the number is issued.
FORMATS = {
    "admission": ("A{yy}-", 4), "application": ("APP{yy}-", 4), "employee": ("E-", 4), "invoice": ("INV{yy}-", 5),
    "receipt": ("R{yy}-", 5), "refund": ("RF{yy}-", 4), "certificate": ("C{yy}-", 4), "transfer": ("TC{yy}-", 4),
    "purchase_order": ("PO{yy}-", 4), "purchase_request": ("PR{yy}-", 4), "complaint": ("CMP{yy}-", 4),
    "gate_pass": ("GP{yy}-", 4), "accession": ("L-", 5), "asset": ("AST-", 4), "ticket": ("T{yy}-", 4),
}


def next_number(db: Session, key: str) -> str:
    return next_numbers(db, key, 1)[0]


def next_numbers(db: Session, key: str, count: int) -> list[str]:
    """Next document numbers for this school. The row lock is held until commit, so numbers never repeat
    and a rolled-back receipt leaves no gap."""
    from app.modules.tenancy.models import NumberSequence

    prefix, digits = FORMATS[key]
    tenant_id = db.info["tenant_id"]
    db.execute(insert(NumberSequence).values(
        id=NumberSequence().id, tenant_id=tenant_id, key=key, prefix=prefix, digits=digits, next_value=1)
        .on_conflict_do_nothing(index_elements=["tenant_id", "key"]))
    row = db.scalars(select(NumberSequence).where(NumberSequence.key == key, NumberSequence.tenant_id == tenant_id)
                     .with_for_update().execution_options(populate_existing=True)).one()
    first, row.next_value = row.next_value, row.next_value + count
    db.flush()
    prefix = row.prefix.replace("{yy}", f"{date.today():%y}")
    return [f"{prefix}{value:0{row.digits}d}" for value in range(first, first + count)]
