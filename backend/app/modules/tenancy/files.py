"""Who may open a stored file. Every download goes through ``can_read``."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import Ctx
from app.core.errors import not_found
from app.modules.tenancy.models import EntityFile, FileObject

# entity name -> (permission to read its attachments, permission to change them)
ATTACHABLE = {
    "students": ("documents.read", "documents.write"), "employees": ("hr.read", "hr.write"),
    "applications": ("admissions.read", "admissions.write"), "announcements": ("communication.read", "communication.send"),
    "lessons": ("lms.read", "lms.author"), "assignments": ("lms.read", "lms.author"), "submissions": ("lms.read", "lms.grade"),
    "expenses": ("finance.read", "finance.write"), "vehicles": ("transport.read", "transport.write"),
    "assets": ("inventory.read", "inventory.write"), "incidents": ("discipline.read", "discipline.write"),
    "calendar_events": ("academics.read", "academics.write"),
    # Question papers: visible only to the people who run the examination.
    "exam_papers": ("exams.manage", "exams.manage"),
}
# Safe for anyone who belongs to the school.
SHARED_KINDS = {"branding", "learning", "notice"}


def can_read(db: Session, ctx: Ctx, file: FileObject) -> bool:
    from app.modules.academics.service import visible_student_filter
    from app.modules.lms.models import Submission
    from app.modules.people.models import Employee, Student
    from app.modules.portal.service import own_student_ids

    if file.kind in SHARED_KINDS or file.uploaded_by == ctx.user_id:
        return True
    family = own_student_ids(db, ctx)
    # A photo is visible to whoever may see that person.
    if db.scalar(select(Student.id).where(Student.photo_file_id == file.id)):
        if ctx.can("students.read"):
            return db.scalar(select(Student.id).where(Student.photo_file_id == file.id, visible_student_filter(db, ctx))) is not None
        return db.scalar(select(Student.id).where(Student.photo_file_id == file.id, Student.id.in_(family))) is not None
    if db.scalar(select(Employee.id).where(Employee.photo_file_id == file.id)):
        return ctx.can("hr.read") or ctx.can("academics.read")
    if file.kind == "finance":
        return ctx.can("finance.read")
    for link in db.scalars(select(EntityFile).where(EntityFile.file_id == file.id)):
        if link.entity == "submissions":
            submission = db.get(Submission, link.entity_id)
            if submission and (submission.student_id in family or _teaches_submission(db, ctx, submission)):
                return True
        elif link.entity == "students":
            if link.entity_id in family:
                return True
            if ctx.can("documents.read") and db.scalar(select(Student.id).where(Student.id == link.entity_id, visible_student_filter(db, ctx))):
                return True
        elif link.entity == "employees" and link.entity_id == ctx.employee_id:
            return True
        elif ctx.can(ATTACHABLE[link.entity][0]):
            return True
    if file.kind == "generated":
        from app.modules.tenancy.models import BackgroundJob

        return db.scalar(select(BackgroundJob.id).where(BackgroundJob.file_id == file.id, BackgroundJob.requested_by == ctx.user_id)) is not None
    return False


def _teaches_submission(db: Session, ctx: Ctx, submission: Any) -> bool:
    from app.modules.lms.assignments import can_grade
    from app.modules.lms.models import Assignment

    return ctx.can("lms.grade") and can_grade(db, ctx, db.get_one(Assignment, submission.assignment_id))


def readable(db: Session, ctx: Ctx, file_id: uuid.UUID) -> FileObject:
    file = db.get(FileObject, file_id)
    if file is None or not can_read(db, ctx, file):
        raise not_found("File")
    return file


def attachments(db: Session, entity: str, ids: Any) -> dict[uuid.UUID, list[dict[str, Any]]]:
    found: dict[uuid.UUID, list[dict[str, Any]]] = {}
    rows = db.execute(select(EntityFile, FileObject).join(FileObject, FileObject.id == EntityFile.file_id)
                      .where(EntityFile.entity == entity, EntityFile.entity_id.in_(set(ids))).order_by(EntityFile.created_at))
    for link, file in rows:
        found.setdefault(link.entity_id, []).append({
            "id": link.id, "file_id": file.id, "name": file.name, "label": link.label or file.name, "mime": file.mime, "size": file.size,
            "status": link.status, "remarks": link.remarks, "created_at": link.created_at})
    return found


def attach(db: Session, entity: str, entity_id: uuid.UUID, file_id: uuid.UUID, label: str = "") -> EntityFile:
    link = EntityFile(entity=entity, entity_id=entity_id, file_id=file_id, label=label)
    db.add(link)
    db.flush()
    return link
