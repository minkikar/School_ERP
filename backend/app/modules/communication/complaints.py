import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, not_found
from app.core.sequence import next_number
from app.modules.communication.models import Complaint, ComplaintUpdate
from app.modules.communication.service import notify, users_with_permission
from app.modules.people.models import Employee

RESPONSE_DAYS = {"safety": 1, "transport": 3, "hostel": 3}


def raise_complaint(db: Session, ctx: Ctx, values: dict[str, Any]) -> Complaint:
    row = Complaint(number=next_number(db, "complaint"), raised_by=ctx.user_id, raised_by_name=ctx.name, due_on=date.today() + timedelta(days=RESPONSE_DAYS.get(values["category"], 7)), **values)
    db.add(row)
    db.flush()
    notify(db, users_with_permission(db, "complaints.write"), "complaint", f"New complaint {row.number}: {row.subject}", f"Category: {row.category}. Respond by {row.due_on:%d %b}.", f"/app/complaints/{row.id}")
    audit(db, ctx, "complaints.create", "complaints", row.id, summary=f"Raised {row.number}")
    return row


def update(db: Session, ctx: Ctx, complaint_id: uuid.UUID, values: dict[str, Any], note: str, internal: bool) -> Complaint:
    row = db.scalars(select(Complaint).where(Complaint.id == complaint_id).with_for_update()).first()
    if row is None:
        raise not_found("Complaint")
    if row.status == "closed":
        raise conflict("This complaint is closed.")
    before = row.status
    if values.get("assigned_to") and values["assigned_to"] != row.assigned_to:
        owner = db.get(Employee, values["assigned_to"])
        if owner is None:
            raise not_found("Staff member")
        notify(db, [owner.user_id], "complaint", f"Complaint {row.number} is now yours", row.subject, f"/app/complaints/{row.id}")
    if values.get("status") == "resolved" and not (values.get("resolution") or row.resolution):
        raise conflict("Write how the complaint was resolved.")
    for name, value in values.items():
        if value is not None:
            setattr(row, name, value)
    if row.status == "open" and row.assigned_to:
        row.status = "in_progress"
    if note:
        db.add(ComplaintUpdate(complaint_id=row.id, author_name=ctx.name, body=note, is_internal=internal))
    if (note and not internal) or row.status != before:
        notify(db, [row.raised_by], "complaint", f"Complaint {row.number}: {row.status.replace('_', ' ')}", note if not internal else "", "/family/complaints")
    audit(db, ctx, "complaints.update", "complaints", row.id, summary=f"{row.number} is {row.status.replace('_', ' ')}")
    db.flush()
    return row


def escalate_overdue(db: Session, today: date) -> int:
    """Complaints past their date go to the people who can act on them, once."""
    count = 0
    for row in db.scalars(select(Complaint).where(Complaint.status.in_(("open", "in_progress")), Complaint.due_on < today, Complaint.escalated_at.is_(None))):
        row.escalated_at = datetime.now(UTC)
        notify(db, users_with_permission(db, "school.read"), "complaint", f"Overdue complaint {row.number}: {row.subject}", f"It was due on {row.due_on:%d %b}." if row.due_on else "", f"/app/complaints/{row.id}")
        count += 1
    return count
