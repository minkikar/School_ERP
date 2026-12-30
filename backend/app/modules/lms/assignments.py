import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.crud import row_dict
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics.models import Subject, TeachingAssignment
from app.modules.academics.service import assigned_sections, current_year, section_names
from app.modules.communication.service import notify, notify_families
from app.modules.lms import courses, gradebook
from app.modules.lms.models import Assignment, Course, Submission
from app.modules.people.models import Employee, Enrolment, Student
from app.modules.tenancy.files import attach, attachments
from app.modules.tenancy.models import EntityFile, FileObject


def need(db: Session, assignment_id: uuid.UUID, lock: bool = False) -> Assignment:
    query = select(Assignment).where(Assignment.id == assignment_id, Assignment.deleted_at.is_(None))
    row = db.scalars(query.with_for_update() if lock else query).first()
    if row is None:
        raise not_found("Assignment")
    return row


def can_grade(db: Session, ctx: Ctx, assignment: Assignment) -> bool:
    if ctx.scope == "school" or (ctx.employee_id and assignment.teacher_id == ctx.employee_id):
        return True
    if assignment.course_id:
        return courses.teaches_course(db, ctx, courses.need_course(db, assignment.course_id))
    return db.scalar(select(TeachingAssignment.id).where(TeachingAssignment.employee_id == ctx.employee_id, TeachingAssignment.subject_id == assignment.subject_id,
                                                         TeachingAssignment.section_id.in_([uuid.UUID(s) for s in assignment.section_ids])).limit(1)) is not None


def need_own(db: Session, ctx: Ctx, assignment_id: uuid.UUID, lock: bool = False) -> Assignment:
    row = need(db, assignment_id, lock)
    if not can_grade(db, ctx, row):
        raise forbidden("This assignment belongs to another teacher.")
    return row


def student_ids(db: Session, assignment: Assignment) -> set[uuid.UUID]:
    if assignment.course_id:
        return courses.student_ids(db, db.get_one(Course, assignment.course_id))
    return set(db.scalars(select(Enrolment.student_id).where(Enrolment.academic_year_id == assignment.academic_year_id, Enrolment.status == "enrolled",
                                                             Enrolment.section_id.in_([uuid.UUID(s) for s in assignment.section_ids]))))


def save(db: Session, ctx: Ctx, values: dict[str, Any], row: Assignment | None = None) -> Assignment:
    if values.get("course_id"):
        course = courses.need_own(db, ctx, values["course_id"])
        values |= {"section_ids": [], "subject_id": course.subject_id}
    else:
        if not values.get("section_ids") or not values.get("subject_id"):
            raise invalid("Choose a course, or a section and a subject.", section_ids="This is required.")
        if ctx.scope != "school" and set(values["section_ids"]) - assigned_sections(db, ctx.employee_id):
            raise forbidden("You can only set homework for sections you teach.")
        values["section_ids"] = [str(s) for s in values["section_ids"]]
    if row is None:
        row = Assignment(academic_year_id=current_year(db).id, teacher_id=ctx.employee_id)
        db.add(row)
    elif db.scalar(select(func.count(Submission.id)).where(Submission.assignment_id == row.id, Submission.status != "draft")) and values["max_marks"] != row.max_marks:
        raise conflict("Work has already been handed in, so the marks can't be changed.")
    for name, value in values.items():
        setattr(row, name, value)
    db.flush()
    return row


def publish(db: Session, ctx: Ctx, row: Assignment) -> Assignment:
    if row.status != "draft":
        raise conflict("This assignment is already published.")
    if row.due_at and row.due_at < datetime.now(UTC):
        raise invalid("The due date has already passed.", due_at="Choose a later time.")
    row.status, row.published_at = "published", datetime.now(UTC)
    if row.course_id:
        gradebook.item_for(db, row.course_id, "assignment", row.id, row.title, row.max_marks)
    subject = db.scalar(select(Subject.name).where(Subject.id == row.subject_id)) or "Homework"
    due = f"Due {row.due_at.astimezone(_zone()):%d %b, %I:%M %p}." if row.due_at else ""
    notify_families(db, student_ids(db, row), "homework", f"{subject}: {row.title}", due, "/learn/assignments", include_students=True)
    audit(db, ctx, "lms.assignment_publish", "assignments", row.id, summary=f"Published {row.title}")
    db.flush()
    return row


def _zone() -> Any:
    from zoneinfo import ZoneInfo

    return ZoneInfo("Asia/Kolkata")


def listing(db: Session, ctx: Ctx, course_id: uuid.UUID | None, status: str) -> list[dict[str, Any]]:
    query = select(Assignment).where(Assignment.deleted_at.is_(None), Assignment.academic_year_id == current_year(db).id)
    if course_id:
        query = query.where(Assignment.course_id == course_id)
    elif ctx.scope != "school":
        query = query.where(Assignment.teacher_id == ctx.employee_id)
    if status:
        query = query.where(Assignment.status == status)
    rows = list(db.scalars(query.order_by(Assignment.due_at.desc().nulls_last(), Assignment.created_at.desc()).limit(200)))
    latest = select(Submission.assignment_id, Submission.student_id, func.max(Submission.attempt).label("attempt")).where(Submission.status != "draft").group_by(Submission.assignment_id, Submission.student_id).subquery()
    counts: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for assignment_id, state, count in db.execute(select(Submission.assignment_id, Submission.status, func.count()).join(
            latest, (latest.c.assignment_id == Submission.assignment_id) & (latest.c.student_id == Submission.student_id) & (latest.c.attempt == Submission.attempt)).group_by(Submission.assignment_id, Submission.status)):
        counts[assignment_id][state] = count
    names, subjects = section_names(db), dict(db.execute(select(Subject.id, Subject.name)).tuples().all())
    titles = dict(db.execute(select(Course.id, Course.title).where(Course.id.in_([r.course_id for r in rows if r.course_id]))).tuples().all())
    return [row_dict(r) | {"subject": subjects.get(r.subject_id), "course": titles.get(r.course_id), "sections": [names.get(uuid.UUID(s)) for s in r.section_ids], "students": len(student_ids(db, r)),
                           "handed_in": sum(counts[r.id].values()), "to_grade": counts[r.id]["submitted"], "graded": counts[r.id]["graded"]} for r in rows]


# Students' side --------------------------------------------------------------------------------------------

def for_student(db: Session, student_id: uuid.UUID) -> list[dict[str, Any]]:
    """Homework and assignments for a student, with their own latest attempt."""
    year = current_year(db)
    section = db.scalar(select(Enrolment.section_id).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled"))
    mine = [c.id for c in courses.courses_of_student(db, student_id)]
    rows = list(db.scalars(select(Assignment).where(Assignment.deleted_at.is_(None), Assignment.academic_year_id == year.id, Assignment.status != "draft",
                or_(Assignment.course_id.in_(mine), Assignment.course_id.is_(None) & Assignment.section_ids.contains([str(section)]))).order_by(Assignment.due_at.nulls_last())))
    latest: dict[uuid.UUID, Submission] = {}
    for submission in db.scalars(select(Submission).where(Submission.student_id == student_id, Submission.assignment_id.in_([r.id for r in rows])).order_by(Submission.attempt)):
        latest[submission.assignment_id] = submission
    subjects, now = dict(db.execute(select(Subject.id, Subject.name)).tuples().all()), datetime.now(UTC)
    teachers = dict(db.execute(select(Employee.id, Employee.full_name)).tuples().all())
    files = attachments(db, "assignments", [r.id for r in rows])
    handed_in = attachments(db, "submissions", [s.id for s in latest.values()])
    result = []
    for row in rows:
        own = latest.get(row.id)
        state = {"submitted": "handed_in", "graded": "graded", "returned": "returned"}.get(own.status) if own and own.status != "draft" else None
        if state is None:
            state = "missing" if row.due_at and row.due_at < now else "to_do"
        result.append(row_dict(row) | {"subject": subjects.get(row.subject_id), "teacher": teachers.get(row.teacher_id), "state": state, "files": files.get(row.id, []),
                                       "submission": _public(own) | {"files": handed_in.get(own.id, [])} if own else None, "can_submit": _why_not(row, own) is None, "reason": _why_not(row, own)})
    return result


def _public(submission: Submission) -> dict[str, Any]:
    data = row_dict(submission, ("tenant_id", "graded_by"))
    if submission.status not in ("graded", "returned"):
        data |= {"marks": None, "feedback": ""}
    return data


def _why_not(row: Assignment, own: Submission | None) -> str | None:
    if row.status == "closed":
        return "This assignment is closed."
    if row.due_at and row.due_at < datetime.now(UTC) and not row.allow_late and not (own and own.status == "returned"):
        return "The due date has passed and late work is not accepted."
    if own and own.status == "submitted" and not row.allow_resubmission:
        return "You have already handed this in."
    if own and own.status == "graded":
        return "This work has been graded."
    return None


def submit(db: Session, ctx: Ctx, assignment_id: uuid.UUID, body: str, file_ids: list[uuid.UUID], final: bool) -> dict[str, Any]:
    if ctx.student_id is None:
        raise forbidden("Only students can hand in work.")
    row = need(db, assignment_id)
    if row.status == "draft" or ctx.student_id not in student_ids(db, row):
        raise not_found("Assignment")
    db.scalars(select(Student).where(Student.id == ctx.student_id).with_for_update()).one()
    own = db.scalars(select(Submission).where(Submission.assignment_id == row.id, Submission.student_id == ctx.student_id).order_by(Submission.attempt.desc())).first()
    if problem := _why_not(row, own):
        raise conflict(problem)
    files = list(db.scalars(select(FileObject).where(FileObject.id.in_(file_ids))))
    if len(files) != len(set(file_ids)) or any(f.uploaded_by != ctx.user_id or f.kind != "submission" for f in files):
        raise invalid("Upload your files again.", files="A file was not found.")
    if final and not body.strip() and not files:
        raise invalid("Write an answer or add a file before handing in.", body="Nothing to hand in.")
    now = datetime.now(UTC)
    # A draft is edited in place. Anything already handed in is kept, and this becomes the next attempt.
    submission = own if own and own.status == "draft" else Submission(assignment_id=row.id, student_id=ctx.student_id, attempt=(own.attempt + 1 if own else 1))
    submission.body = body
    if final:
        submission.status, submission.submitted_at = "submitted", now
        submission.is_late = bool(row.due_at and now > row.due_at and not (own and own.status == "returned"))
    db.add(submission)
    db.flush()
    for link in db.scalars(select(EntityFile).where(EntityFile.entity == "submissions", EntityFile.entity_id == submission.id)):
        if link.file_id not in file_ids:
            db.delete(link)
    present = set(db.scalars(select(EntityFile.file_id).where(EntityFile.entity == "submissions", EntityFile.entity_id == submission.id)))
    for file in files:
        if file.id not in present:
            attach(db, "submissions", submission.id, file.id, file.name)
    if final:
        audit(db, ctx, "lms.submit", "submissions", submission.id, summary=f"Handed in {row.title}")
    db.flush()
    return _public(submission) | {"files": attachments(db, "submissions", [submission.id]).get(submission.id, [])}


# Grading ---------------------------------------------------------------------------------------------------

def submissions(db: Session, ctx: Ctx, assignment_id: uuid.UUID) -> dict[str, Any]:
    row = need_own(db, ctx, assignment_id)
    ids = student_ids(db, row)
    attempts: dict[uuid.UUID, list[Submission]] = defaultdict(list)
    for submission in db.scalars(select(Submission).where(Submission.assignment_id == row.id, Submission.status != "draft").order_by(Submission.attempt.desc())):
        attempts[submission.student_id].append(submission)
    files = attachments(db, "submissions", [s.id for rows in attempts.values() for s in rows])
    names = section_names(db)
    people = db.execute(select(Student.id, Student.full_name, Enrolment.roll_no, Enrolment.section_id).join(Enrolment, Enrolment.student_id == Student.id).where(
        Student.id.in_(ids | set(attempts)), Enrolment.academic_year_id == row.academic_year_id).order_by(Enrolment.section_id, Enrolment.roll_no))
    return {"assignment": row_dict(row) | {"files": attachments(db, "assignments", [row.id]).get(row.id, [])},
            "students": [{"id": p.id, "name": p.full_name, "roll_no": p.roll_no, "section": names.get(p.section_id),
                          "attempts": [row_dict(s) | {"files": files.get(s.id, [])} for s in attempts.get(p.id, [])]} for p in people]}


def grade(db: Session, ctx: Ctx, submission_id: uuid.UUID, marks: Decimal | None, feedback: str, return_for_changes: bool) -> dict[str, Any]:
    submission = db.scalars(select(Submission).where(Submission.id == submission_id).with_for_update()).first()
    if submission is None or submission.status == "draft":
        raise not_found("Submission")
    row = need_own(db, ctx, submission.assignment_id)
    newest = db.scalar(select(func.max(Submission.attempt)).where(Submission.assignment_id == row.id, Submission.student_id == submission.student_id, Submission.status != "draft"))
    if submission.attempt != newest:
        raise conflict("The student has handed in a newer version. Grade that one.")
    before = {"marks": float(submission.marks) if submission.marks is not None else None, "status": submission.status}
    if return_for_changes:
        if not feedback:
            raise invalid("Say what should change.", feedback="This is required.")
        submission.status, submission.marks, submission.penalty = "returned", None, Decimal(0)
    else:
        if marks is None or marks > row.max_marks:
            raise invalid(f"Enter marks from 0 to {row.max_marks:g}.", marks="Outside the allowed range.")
        penalty = (marks * row.late_penalty_percent / 100).quantize(Decimal("0.01")) if submission.is_late else Decimal(0)
        submission.status, submission.marks, submission.penalty = "graded", marks - penalty, penalty
    submission.feedback, submission.graded_by, submission.graded_at = feedback, ctx.user_id, datetime.now(UTC)
    if row.course_id:
        item = gradebook.item_for(db, row.course_id, "assignment", row.id, row.title, row.max_marks)
        gradebook.set_grade(db, item, submission.student_id, submission.marks, feedback)
    student = db.get_one(Student, submission.student_id)
    if return_for_changes:
        notify(db, [student.user_id], "assignment_graded", f"Changes asked for: {row.title}", feedback, "/learn/assignments", student_id=student.id)
    else:
        notify_families(db, [student.id], "assignment_graded", f"{row.title}: {submission.marks:g} of {row.max_marks:g}", feedback, "/learn/assignments", include_students=True)
    audit(db, ctx, "lms.grade", "submissions", submission.id, summary=f"{'Returned' if return_for_changes else 'Graded'} {student.full_name}'s work",
          changes={"marks": [before["marks"], float(submission.marks) if submission.marks is not None else None], "status": [before["status"], submission.status]})
    db.flush()
    return row_dict(submission)


def remind_deadlines(db: Session) -> int:
    """The evening before: tell students who haven't handed in yet."""
    now, count = datetime.now(UTC), 0
    for row in db.scalars(select(Assignment).where(Assignment.status == "published", Assignment.deleted_at.is_(None), Assignment.due_at.between(now, now + timedelta(hours=36)))):
        done = set(db.scalars(select(Submission.student_id).where(Submission.assignment_id == row.id, Submission.status != "draft")))
        waiting = student_ids(db, row) - done
        users = db.scalars(select(Student.user_id).where(Student.id.in_(waiting)))
        count += notify(db, users, "assignment_due", f"Due soon: {row.title}", f"Hand in by {row.due_at.astimezone(_zone()):%d %b, %I:%M %p}." if row.due_at else "", "/learn/assignments")
    return count
