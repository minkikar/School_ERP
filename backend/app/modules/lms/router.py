import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core import cache
from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import describe, page_body, row_dict
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics.models import SchoolClass, Subject
from app.modules.academics.service import current_year, section_names
from app.modules.communication.service import notify
from app.modules.lms import assignments, courses, gradebook, quizzes
from app.modules.lms import models as m
from app.modules.people.models import Employee, Enrolment, Student
from app.modules.tenancy.files import attachments
from app.modules.tenancy.models import FileObject

router = APIRouter(tags=["Learning"])
describe(m.Course, lambda t: t.title, ("title",), "lms.read")
describe(m.QuestionBank, lambda t: t.name, ("name",), "lms.read")
READ, AUTHOR, GRADE = [require("lms.read")], [require("lms.author")], [require("lms.grade")]
Title = Annotated[str, Field(min_length=2, max_length=200)]
Marks = Annotated[Decimal, Field(gt=0, le=1000)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CourseBody(Body):
    title: Annotated[str, Field(min_length=2, max_length=160)]
    summary: Annotated[str, Field(max_length=4000)] = ""
    category: Literal["subject", "revision", "skill", "club", "staff_training"] = "subject"
    subject_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    teacher_id: uuid.UUID | None = None
    audience: Literal["section", "selected"] = "section"
    section_ids: Annotated[list[uuid.UUID], Field(max_length=40)] = []


class CourseStatus(Body):
    status: Literal["draft", "published", "archived"]


class UnitBody(Body):
    title: Annotated[str, Field(min_length=1, max_length=160)]


class LessonBody(Body):
    unit_id: uuid.UUID
    title: Title
    kind: Literal["text", "video", "document", "link"] = "text"
    body: Annotated[str, Field(max_length=60_000)] = ""
    url: Annotated[str, Field(max_length=500, pattern=r"^(https?://.+)?$")] = ""
    file_id: uuid.UUID | None = None
    minutes: Annotated[int, Field(ge=1, le=600)] = 10
    prerequisite_id: uuid.UUID | None = None
    is_published: bool = True


class Order(Body):
    ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]


class Students(Body):
    student_ids: Annotated[list[uuid.UUID], Field(max_length=500)]


class AssignmentBody(Body):
    kind: Literal["homework", "assignment", "project"] = "assignment"
    course_id: uuid.UUID | None = None
    section_ids: Annotated[list[uuid.UUID], Field(max_length=40)] = []
    subject_id: uuid.UUID | None = None
    title: Title
    instructions: Annotated[str, Field(max_length=20_000)] = ""
    max_marks: Marks = Decimal(10)
    due_at: datetime | None = None
    allow_late: bool = True
    late_penalty_percent: Annotated[int, Field(ge=0, le=100)] = 0
    allow_resubmission: bool = True


class GradeBody(Body):
    marks: Annotated[Decimal, Field(ge=0, le=1000)] | None = None
    feedback: Annotated[str, Field(max_length=5000)] = ""
    return_for_changes: bool = False


class BankBody(Body):
    name: Annotated[str, Field(min_length=2, max_length=160)]
    subject_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    description: Annotated[str, Field(max_length=300)] = ""


class QuestionBody(Body):
    kind: Literal[m.QUESTION_KINDS]  # type: ignore[valid-type]
    prompt: Annotated[str, Field(min_length=3, max_length=10_000)]
    options: dict[str, Any] = {}
    answer: dict[str, Any] = {}
    marks: Marks = Decimal(1)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    topic: Annotated[str, Field(max_length=120)] = ""
    explanation: Annotated[str, Field(max_length=5000)] = ""


class QuizBody(Body):
    title: Title
    kind: Literal["quiz", "online_exam"] = "quiz"
    instructions: Annotated[str, Field(max_length=5000)] = ""
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    minutes: Annotated[int, Field(ge=1, le=600)] | None = None
    attempts_allowed: Annotated[int, Field(ge=1, le=20)] = 1
    scoring: Literal["highest", "average", "first", "last"] = "highest"
    shuffle_questions: bool = False
    shuffle_options: bool = False
    negative_percent: Annotated[int, Field(ge=0, le=100)] = 0
    pass_percent: Annotated[int, Field(ge=0, le=100)] = 33
    draw_count: Annotated[int, Field(ge=1, le=500)] | None = None
    results: Literal["immediately", "after_close", "when_released"] = "immediately"


class QuizRow(Body):
    question_id: uuid.UUID
    marks: Marks | None = None


class QuizQuestions(Body):
    questions: Annotated[list[QuizRow], Field(max_length=300)]


class Pick(Body):
    bank_id: uuid.UUID
    count: Annotated[int, Field(ge=1, le=100)]
    difficulty: Literal["easy", "medium", "hard"] | None = None
    exclude: list[uuid.UUID] = []


class AnswerGrade(Body):
    question_id: uuid.UUID
    marks: Annotated[Decimal, Field(ge=0, le=1000)]
    feedback: Annotated[str, Field(max_length=600)] = ""


class AnswerGrades(Body):
    rows: Annotated[list[AnswerGrade], Field(min_length=1, max_length=300)]


class CategoryBody(Body):
    id: uuid.UUID | None = None
    name: Annotated[str, Field(min_length=1, max_length=80)]
    weight: Annotated[Decimal, Field(ge=0, le=100)]
    drop_lowest: Annotated[int, Field(ge=0, le=5)] = 0


class Categories(Body):
    categories: Annotated[list[CategoryBody], Field(min_length=1, max_length=12)]


class ItemBody(Body):
    category_id: uuid.UUID
    title: Title
    max_marks: Marks = Decimal(100)
    never_drop: bool = False


class CellBody(Body):
    student_id: uuid.UUID
    marks: Annotated[Decimal, Field(ge=0, le=1000)] | None = None
    is_excused: bool = False
    feedback: Annotated[str, Field(max_length=600)] = ""


class ThreadBody(Body):
    kind: Literal["discussion", "doubt"] = "discussion"
    title: Title
    body: Annotated[str, Field(min_length=2, max_length=10_000)]
    lesson_id: uuid.UUID | None = None


class PostBody(Body):
    body: Annotated[str, Field(min_length=1, max_length=10_000)]


class Moderate(Body):
    is_pinned: bool | None = None
    is_hidden: bool | None = None
    status: Literal["open", "answered", "closed"] | None = None


# Courses and lessons ---------------------------------------------------------------------------------------

@router.get("/courses", dependencies=READ)
def list_courses(db: Db, ctx: Member, status: str = "", q: str = "", class_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    query = select(m.Course).where(m.Course.deleted_at.is_(None), m.Course.academic_year_id == current_year(db).id)
    if status:
        query = query.where(m.Course.status == status)
    if class_id:
        query = query.where(m.Course.class_id == class_id)
    if q.strip():
        query = query.where(m.Course.title.ilike(f"%{q.strip()}%"))
    rows = [c for c in db.scalars(query.order_by(m.Course.title)) if courses.teaches_course(db, ctx, c)]
    return [c | {"students": len(courses.student_ids(db, o))} for c, o in zip(courses.describe_courses(db, rows), rows, strict=True)]


@router.post("/courses", status_code=201, dependencies=AUTHOR)
def create_course(body: CourseBody, db: Db, ctx: Member) -> dict[str, Any]:
    course = courses.create_course(db, ctx, body.model_dump())
    audit(db, ctx, "lms.course_create", "courses", course.id, summary=f"Created {course.title}")
    return row_dict(course)


@router.get("/courses/{course_id}", dependencies=READ)
def read_course(course_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    course = courses.need_own(db, ctx, course_id)
    return courses.describe_courses(db, [course])[0] | {"students": len(courses.student_ids(db, course)), "units": courses.outline(db, course)}


@router.put("/courses/{course_id}", dependencies=AUTHOR)
def update_course(course_id: uuid.UUID, body: CourseBody, db: Db, ctx: Member) -> dict[str, Any]:
    course, values = courses.need_own(db, ctx, course_id), body.model_dump()
    courses.check_course(db, ctx, values)
    values["section_ids"] = [str(s) for s in values["section_ids"]]
    values["teacher_id"] = values["teacher_id"] or course.teacher_id
    for name, value in values.items():
        setattr(course, name, value)
    audit(db, ctx, "lms.course_update", "courses", course.id, summary=f"Changed {course.title}")
    db.flush()
    return row_dict(course)


@router.post("/courses/{course_id}/status", dependencies=AUTHOR)
def course_status(course_id: uuid.UUID, body: CourseStatus, db: Db, ctx: Member) -> dict[str, Any]:
    course = courses.need_own(db, ctx, course_id)
    if body.status == "published":
        courses.ready_to_publish(db, course)
    course.status = body.status
    audit(db, ctx, "lms.course_status", "courses", course.id, summary=f"{course.title} is now {body.status}")
    db.flush()
    return row_dict(course)


@router.delete("/courses/{course_id}", status_code=204, dependencies=AUTHOR)
def delete_course(course_id: uuid.UUID, db: Db, ctx: Member) -> None:
    course = courses.need_own(db, ctx, course_id)
    if course.status == "published":
        raise conflict("Archive the course before deleting it.")
    course.deleted_at = datetime.now(UTC)
    audit(db, ctx, "lms.course_delete", "courses", course.id, summary=f"Deleted {course.title}")


@router.put("/courses/{course_id}/students", dependencies=AUTHOR)
def set_students(course_id: uuid.UUID, body: Students, db: Db, ctx: Member) -> dict[str, int]:
    """Chooses students by hand, for courses not tied to whole sections."""
    course = courses.need_own(db, ctx, course_id)
    if course.audience != "selected":
        raise conflict("This course follows its sections. Change who it is for first.")
    valid = set(db.scalars(select(Student.id).where(Student.id.in_(body.student_ids), Student.status == "active", Student.deleted_at.is_(None))))
    rows = {r.student_id: r for r in db.scalars(select(m.CourseEnrolment).where(m.CourseEnrolment.course_id == course_id))}
    for student_id, row in rows.items():
        if student_id not in valid:
            row.status = "removed"
        elif row.status == "removed":
            row.status = "active"
    db.add_all(m.CourseEnrolment(course_id=course_id, student_id=s) for s in valid - set(rows))
    audit(db, ctx, "lms.course_students", "courses", course.id, summary=f"{len(valid)} students in {course.title}")
    return {"students": len(valid)}


@router.get("/courses/{course_id}/students", dependencies=READ)
def list_students(course_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    return _people(db, courses.need_own(db, ctx, course_id))


def _people(db: Session, course: m.Course) -> list[dict[str, Any]]:
    names = section_names(db)
    return [{"id": r.id, "name": r.full_name, "roll_no": r.roll_no, "section": names.get(r.section_id)} for r in db.execute(
        select(Student.id, Student.full_name, Enrolment.roll_no, Enrolment.section_id).join(Enrolment, Enrolment.student_id == Student.id).where(
            Student.id.in_(courses.student_ids(db, course)), Enrolment.academic_year_id == course.academic_year_id).order_by(Enrolment.section_id, Enrolment.roll_no))]


@router.post("/courses/{course_id}/units", status_code=201, dependencies=AUTHOR)
def add_unit(course_id: uuid.UUID, body: UnitBody, db: Db, ctx: Member) -> dict[str, Any]:
    courses.need_own(db, ctx, course_id)
    last = db.scalar(select(func.max(m.CourseUnit.position)).where(m.CourseUnit.course_id == course_id))
    unit = m.CourseUnit(course_id=course_id, title=body.title, position=(last if last is not None else -1) + 1)
    db.add(unit)
    db.flush()
    return row_dict(unit)


def _unit(db: Session, ctx: Ctx, unit_id: uuid.UUID) -> m.CourseUnit:
    unit = db.get(m.CourseUnit, unit_id)
    if unit is None:
        raise not_found("Unit")
    courses.need_own(db, ctx, unit.course_id)
    return unit


@router.patch("/course-units/{unit_id}", dependencies=AUTHOR)
def rename_unit(unit_id: uuid.UUID, body: UnitBody, db: Db, ctx: Member) -> dict[str, Any]:
    unit = _unit(db, ctx, unit_id)
    unit.title = body.title
    db.flush()
    return row_dict(unit)


@router.delete("/course-units/{unit_id}", status_code=204, dependencies=AUTHOR)
def delete_unit(unit_id: uuid.UUID, db: Db, ctx: Member) -> None:
    unit = _unit(db, ctx, unit_id)
    if db.scalar(select(func.count(m.Lesson.id)).where(m.Lesson.unit_id == unit_id)):
        raise conflict("Move or delete the lessons in this unit first.")
    db.delete(unit)


def _check_lesson(db: Session, ctx: Ctx, course_id: uuid.UUID, lesson: m.Lesson) -> None:
    if _unit(db, ctx, lesson.unit_id).course_id != course_id:
        raise invalid("Choose a unit of this course.", unit_id="Wrong course.")
    if lesson.kind == "link" and not lesson.url:
        raise invalid("Add the web address.", url="This is required.")
    if lesson.kind in ("video", "document") and not (lesson.file_id or lesson.url):
        raise invalid("Upload a file or add a web address.", file_id="This is required.")
    if lesson.file_id and ((file := db.get(FileObject, lesson.file_id)) is None or file.kind != "learning"):
        raise invalid("Upload the file again.", file_id="Not found.")
    courses.check_prerequisite(db, lesson)


@router.post("/courses/{course_id}/lessons", status_code=201, dependencies=AUTHOR)
def add_lesson(course_id: uuid.UUID, body: LessonBody, db: Db, ctx: Member) -> dict[str, Any]:
    courses.need_own(db, ctx, course_id)
    last = db.scalar(select(func.max(m.Lesson.position)).where(m.Lesson.course_id == course_id))
    lesson = m.Lesson(course_id=course_id, position=(last if last is not None else -1) + 1, **body.model_dump())
    _check_lesson(db, ctx, course_id, lesson)
    db.add(lesson)
    db.flush()
    audit(db, ctx, "lms.lesson_create", "lessons", lesson.id, summary=f"Added lesson {lesson.title}")
    return row_dict(lesson)


def _lesson(db: Session, ctx: Ctx, lesson_id: uuid.UUID) -> m.Lesson:
    lesson = db.get(m.Lesson, lesson_id)
    if lesson is None:
        raise not_found("Lesson")
    courses.need_own(db, ctx, lesson.course_id)
    return lesson


@router.put("/lessons/{lesson_id}", dependencies=AUTHOR)
def update_lesson(lesson_id: uuid.UUID, body: LessonBody, db: Db, ctx: Member) -> dict[str, Any]:
    lesson = _lesson(db, ctx, lesson_id)
    for name, value in body.model_dump().items():
        setattr(lesson, name, value)
    _check_lesson(db, ctx, lesson.course_id, lesson)
    db.flush()
    return row_dict(lesson)


@router.delete("/lessons/{lesson_id}", status_code=204, dependencies=AUTHOR)
def delete_lesson(lesson_id: uuid.UUID, db: Db, ctx: Member) -> None:
    lesson = _lesson(db, ctx, lesson_id)
    if db.scalar(select(m.LessonProgress.id).where(m.LessonProgress.lesson_id == lesson_id).limit(1)):
        raise conflict("Students have opened this lesson. Unpublish it instead, so their progress is kept.")
    audit(db, ctx, "lms.lesson_delete", "lessons", lesson.id, summary=f"Deleted lesson {lesson.title}")
    db.delete(lesson)


@router.put("/courses/{course_id}/lesson-order", status_code=204, dependencies=AUTHOR)
def order_lessons(course_id: uuid.UUID, body: Order, db: Db, ctx: Member) -> None:
    courses.need_own(db, ctx, course_id)
    lessons = {x.id: x for x in db.scalars(select(m.Lesson).where(m.Lesson.course_id == course_id))}
    if set(body.ids) != set(lessons):
        raise conflict("The lessons have changed. Reload the page.")
    for position, lesson_id in enumerate(body.ids):
        lessons[lesson_id].position = position


@router.get("/courses/{course_id}/analytics", dependencies=READ)
def course_analytics(course_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return courses.analytics(db, courses.need_own(db, ctx, course_id))


# Assignments -----------------------------------------------------------------------------------------------

@router.get("/assignments", dependencies=READ)
def list_assignments(db: Db, ctx: Member, course_id: uuid.UUID | None = None, status: str = "") -> list[dict[str, Any]]:
    if course_id:
        courses.need_own(db, ctx, course_id)
    return assignments.listing(db, ctx, course_id, status)


@router.post("/assignments", status_code=201, dependencies=AUTHOR)
def create_assignment(body: AssignmentBody, db: Db, ctx: Member) -> dict[str, Any]:
    row = assignments.save(db, ctx, body.model_dump())
    audit(db, ctx, "lms.assignment_create", "assignments", row.id, summary=f"Created {row.title}")
    return row_dict(row)


@router.put("/assignments/{assignment_id}", dependencies=AUTHOR)
def update_assignment(assignment_id: uuid.UUID, body: AssignmentBody, db: Db, ctx: Member) -> dict[str, Any]:
    row = assignments.save(db, ctx, body.model_dump(), assignments.need_own(db, ctx, assignment_id, lock=True))
    audit(db, ctx, "lms.assignment_update", "assignments", row.id, summary=f"Changed {row.title}")
    return row_dict(row)


@router.post("/assignments/{assignment_id}/publish", dependencies=AUTHOR)
def publish_assignment(assignment_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(assignments.publish(db, ctx, assignments.need_own(db, ctx, assignment_id, lock=True)))


@router.post("/assignments/{assignment_id}/close", dependencies=AUTHOR)
def close_assignment(assignment_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    row = assignments.need_own(db, ctx, assignment_id, lock=True)
    row.status = "closed"
    db.flush()
    return row_dict(row)


@router.delete("/assignments/{assignment_id}", status_code=204, dependencies=AUTHOR)
def delete_assignment(assignment_id: uuid.UUID, db: Db, ctx: Member) -> None:
    row = assignments.need_own(db, ctx, assignment_id, lock=True)
    if db.scalar(select(m.Submission.id).where(m.Submission.assignment_id == row.id, m.Submission.status != "draft").limit(1)):
        raise conflict("Students have handed in work. Close the assignment instead.")
    row.deleted_at = datetime.now(UTC)
    audit(db, ctx, "lms.assignment_delete", "assignments", row.id, summary=f"Deleted {row.title}")


@router.get("/assignments/{assignment_id}/submissions", dependencies=GRADE)
def submissions(assignment_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return assignments.submissions(db, ctx, assignment_id)


@router.post("/submissions/{submission_id}/grade", dependencies=GRADE)
def grade_submission(submission_id: uuid.UUID, body: GradeBody, db: Db, ctx: Member) -> dict[str, Any]:
    return assignments.grade(db, ctx, submission_id, body.marks, body.feedback, body.return_for_changes)


# Question banks --------------------------------------------------------------------------------------------

@router.get("/question-banks", dependencies=AUTHOR)
def banks(db: Db) -> list[dict[str, Any]]:
    counts = quizzes.bank_counts(db)
    return [row_dict(b) | {"questions": counts.get(b.id, 0), "subject": s, "class": c} for b, s, c in db.execute(select(m.QuestionBank, Subject.name, SchoolClass.name).outerjoin(
        Subject, Subject.id == m.QuestionBank.subject_id).outerjoin(SchoolClass, SchoolClass.id == m.QuestionBank.class_id).order_by(m.QuestionBank.name))]


def _bank(db: Session, bank_id: uuid.UUID) -> m.QuestionBank:
    bank = db.get(m.QuestionBank, bank_id)
    if bank is None:
        raise not_found("Question bank")
    return bank


@router.post("/question-banks", status_code=201, dependencies=AUTHOR)
def create_bank(body: BankBody, db: Db, ctx: Member) -> dict[str, Any]:
    from app.core.crud import check_references

    check_references(db, m.QuestionBank, body.model_dump())
    bank = m.QuestionBank(**body.model_dump())
    db.add(bank)
    db.flush()
    audit(db, ctx, "lms.bank_create", "question_banks", bank.id, summary=f"Created question bank {bank.name}")
    return row_dict(bank)


@router.delete("/question-banks/{bank_id}", status_code=204, dependencies=AUTHOR)
def delete_bank(bank_id: uuid.UUID, db: Db, ctx: Member) -> None:
    bank = _bank(db, bank_id)
    if quizzes.bank_counts(db).get(bank_id):
        raise conflict("Delete or move the questions in this bank first.")
    audit(db, ctx, "lms.bank_delete", "question_banks", bank.id, summary=f"Deleted question bank {bank.name}")
    db.delete(bank)


@router.get("/question-banks/{bank_id}/questions", dependencies=AUTHOR)
def questions(bank_id: uuid.UUID, db: Db, q: str = "", kind: str = "", difficulty: str = "", page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 50) -> dict[str, Any]:
    _bank(db, bank_id)
    query = select(m.Question).where(m.Question.bank_id == bank_id, m.Question.deleted_at.is_(None))
    if q.strip():
        query = query.where(m.Question.prompt.ilike(f"%{q.strip()}%") | m.Question.topic.ilike(f"%{q.strip()}%"))
    if kind:
        query = query.where(m.Question.kind == kind)
    if difficulty:
        query = query.where(m.Question.difficulty == difficulty)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    return page_body([row_dict(r) for r in db.scalars(query.order_by(m.Question.created_at).limit(page_size).offset((page - 1) * page_size))], total, page, page_size)


@router.post("/question-banks/{bank_id}/questions", status_code=201, dependencies=AUTHOR)
def add_question(bank_id: uuid.UUID, body: QuestionBody, db: Db, ctx: Member) -> dict[str, Any]:
    _bank(db, bank_id)
    values = body.model_dump()
    values["options"], values["answer"] = quizzes.check_question(body.kind, body.options, body.answer)
    question = m.Question(bank_id=bank_id, **values)
    db.add(question)
    db.flush()
    audit(db, ctx, "lms.question_create", "questions", question.id, summary="Added a question")
    return row_dict(question)


def _question(db: Session, question_id: uuid.UUID) -> m.Question:
    question = db.get(m.Question, question_id)
    if question is None or question.deleted_at:
        raise not_found("Question")
    return question


@router.put("/questions/{question_id}", dependencies=AUTHOR)
def update_question(question_id: uuid.UUID, body: QuestionBody, db: Db, ctx: Member) -> dict[str, Any]:
    question = _question(db, question_id)
    if db.scalar(select(m.QuizAnswer.id).where(m.QuizAnswer.question_id == question_id).limit(1)):
        raise conflict("Students have answered this question, so it can't be changed. Add a new version instead.")
    values = body.model_dump()
    values["options"], values["answer"] = quizzes.check_question(body.kind, body.options, body.answer)
    for name, value in values.items():
        setattr(question, name, value)
    audit(db, ctx, "lms.question_update", "questions", question.id, summary="Changed a question")
    db.flush()
    return row_dict(question)


@router.delete("/questions/{question_id}", status_code=204, dependencies=AUTHOR)
def delete_question(question_id: uuid.UUID, db: Db, ctx: Member) -> None:
    question = _question(db, question_id)
    if db.scalar(select(m.QuizQuestion.id).join(m.Quiz, m.Quiz.id == m.QuizQuestion.quiz_id).where(m.QuizQuestion.question_id == question_id, m.Quiz.status == "draft", m.Quiz.deleted_at.is_(None)).limit(1)):
        raise conflict("A draft quiz uses this question. Remove it there first.")
    question.deleted_at = datetime.now(UTC)
    audit(db, ctx, "lms.question_delete", "questions", question.id, summary="Deleted a question")


# Quizzes ---------------------------------------------------------------------------------------------------

@router.get("/courses/{course_id}/quizzes", dependencies=READ)
def list_quizzes(course_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    courses.need_own(db, ctx, course_id)
    counts = dict(db.execute(select(m.QuizQuestion.quiz_id, func.count()).group_by(m.QuizQuestion.quiz_id)).tuples().all())
    waiting = dict(db.execute(select(m.QuizAttempt.quiz_id, func.count()).where(m.QuizAttempt.status == "submitted").group_by(m.QuizAttempt.quiz_id)).tuples().all())
    taken = dict(db.execute(select(m.QuizAttempt.quiz_id, func.count(func.distinct(m.QuizAttempt.student_id))).group_by(m.QuizAttempt.quiz_id)).tuples().all())
    return [row_dict(q) | {"questions": counts.get(q.id, 0), "to_grade": waiting.get(q.id, 0), "taken": taken.get(q.id, 0)} for q in db.scalars(
        select(m.Quiz).where(m.Quiz.course_id == course_id, m.Quiz.deleted_at.is_(None)).order_by(m.Quiz.created_at.desc()))]


@router.post("/courses/{course_id}/quizzes", status_code=201, dependencies=AUTHOR)
def create_quiz(course_id: uuid.UUID, body: QuizBody, db: Db, ctx: Member) -> dict[str, Any]:
    courses.need_own(db, ctx, course_id)
    quizzes.check_quiz(body.model_dump())
    quiz = m.Quiz(course_id=course_id, **body.model_dump())
    db.add(quiz)
    db.flush()
    audit(db, ctx, "lms.quiz_create", "quizzes", quiz.id, summary=f"Created {quiz.title}")
    return row_dict(quiz)


@router.get("/quizzes/{quiz_id}", dependencies=READ)
def read_quiz(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    quiz = quizzes.need_own(db, ctx, quiz_id)
    rows = [row_dict(q) | {"worth": float(link.marks)} for link, q in db.execute(select(m.QuizQuestion, m.Question).join(m.Question, m.Question.id == m.QuizQuestion.question_id)
            .where(m.QuizQuestion.quiz_id == quiz_id).order_by(m.QuizQuestion.position))]
    return row_dict(quiz) | {"questions": rows, "locked": quizzes.has_attempts(db, quiz_id), "course": db.get_one(m.Course, quiz.course_id).title}


@router.put("/quizzes/{quiz_id}", dependencies=AUTHOR)
def update_quiz(quiz_id: uuid.UUID, body: QuizBody, db: Db, ctx: Member) -> dict[str, Any]:
    quiz, values = quizzes.need_own(db, ctx, quiz_id, lock=True), body.model_dump()
    quizzes.check_quiz(values)
    if quizzes.has_attempts(db, quiz_id):
        fixed = {"negative_percent", "draw_count", "minutes", "shuffle_questions", "shuffle_options"}
        if any(values[f] != getattr(quiz, f) for f in fixed):
            raise conflict("Students have started, so timing, marking and question order are fixed. Other settings can still change.")
    for name, value in values.items():
        setattr(quiz, name, value)
    audit(db, ctx, "lms.quiz_update", "quizzes", quiz.id, summary=f"Changed {quiz.title}")
    db.flush()
    return row_dict(quiz)


@router.put("/quizzes/{quiz_id}/questions", status_code=204, dependencies=AUTHOR)
def quiz_questions(quiz_id: uuid.UUID, body: QuizQuestions, db: Db, ctx: Member) -> None:
    quizzes.set_questions(db, quizzes.need_own(db, ctx, quiz_id, lock=True), [r.model_dump() for r in body.questions])


@router.post("/quizzes/{quiz_id}/pick", dependencies=AUTHOR)
def pick_questions(quiz_id: uuid.UUID, body: Pick, db: Db, ctx: Member) -> dict[str, list[uuid.UUID]]:
    quizzes.need_own(db, ctx, quiz_id)
    return {"question_ids": quizzes.random_pick(db, body.bank_id, body.count, body.difficulty, set(body.exclude))}


@router.post("/quizzes/{quiz_id}/publish", dependencies=AUTHOR)
def publish_quiz(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(quizzes.publish(db, ctx, quizzes.need_own(db, ctx, quiz_id, lock=True)))


@router.post("/quizzes/{quiz_id}/close", dependencies=AUTHOR)
def close_quiz(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    quiz = quizzes.need_own(db, ctx, quiz_id, lock=True)
    for attempt in list(db.scalars(select(m.QuizAttempt).where(m.QuizAttempt.quiz_id == quiz_id, m.QuizAttempt.status == "in_progress").with_for_update())):
        quizzes.finish(db, attempt, auto=True)
    quiz.status, quiz.closes_at = "closed", min(quiz.closes_at or datetime.now(UTC), datetime.now(UTC))
    audit(db, ctx, "lms.quiz_close", "quizzes", quiz.id, summary=f"Closed {quiz.title}")
    db.flush()
    return row_dict(quiz)


@router.post("/quizzes/{quiz_id}/release", dependencies=GRADE)
def release_results(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    quiz = quizzes.need_own(db, ctx, quiz_id, lock=True)
    quiz.results_released = True
    users = db.scalars(select(Student.user_id).join(m.QuizAttempt, m.QuizAttempt.student_id == Student.id).where(m.QuizAttempt.quiz_id == quiz_id))
    notify(db, users, "assignment_graded", f"Results are out: {quiz.title}", "", f"/learn/quizzes/{quiz.id}")
    audit(db, ctx, "lms.quiz_release", "quizzes", quiz.id, summary=f"Released results of {quiz.title}")
    db.flush()
    return row_dict(quiz)


@router.delete("/quizzes/{quiz_id}", status_code=204, dependencies=AUTHOR)
def delete_quiz(quiz_id: uuid.UUID, db: Db, ctx: Member) -> None:
    quiz = quizzes.need_own(db, ctx, quiz_id, lock=True)
    if quizzes.has_attempts(db, quiz_id):
        raise conflict("Students have taken this quiz. Close it instead.")
    quiz.deleted_at = datetime.now(UTC)
    audit(db, ctx, "lms.quiz_delete", "quizzes", quiz.id, summary=f"Deleted {quiz.title}")


@router.get("/quizzes/{quiz_id}/results", dependencies=GRADE)
def quiz_results(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return quizzes.overview(db, ctx, quizzes.need_own(db, ctx, quiz_id))


@router.get("/quiz-attempts/{attempt_id}", dependencies=GRADE)
def read_attempt(attempt_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    attempt = quizzes.need_attempt(db, attempt_id)
    quizzes.need_own(db, ctx, attempt.quiz_id)
    return quizzes.result(db, attempt, staff=True) | {"student": db.get_one(Student, attempt.student_id).full_name}


@router.post("/quiz-attempts/{attempt_id}/grade", dependencies=GRADE)
def grade_attempt(attempt_id: uuid.UUID, body: AnswerGrades, db: Db, ctx: Member) -> dict[str, Any]:
    return quizzes.grade_answers(db, ctx, attempt_id, [r.model_dump() for r in body.rows])


# Gradebook -------------------------------------------------------------------------------------------------

@router.get("/courses/{course_id}/gradebook", dependencies=GRADE)
def read_gradebook(course_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    course = courses.need_own(db, ctx, course_id)
    return gradebook.book(db, course, _people(db, course))


@router.put("/courses/{course_id}/gradebook/categories", dependencies=GRADE)
def set_categories(course_id: uuid.UUID, body: Categories, db: Db, ctx: Member) -> dict[str, Any]:
    course = courses.need_own(db, ctx, course_id)
    if sum(c.weight for c in body.categories) != 100:
        raise invalid("The weights must add up to 100.", categories="Weights must total 100.")
    rows = {c.id: c for c in db.scalars(select(m.GradeCategory).where(m.GradeCategory.course_id == course_id))}
    keep = {c.id for c in body.categories if c.id}
    for category_id, row in rows.items():
        if category_id not in keep:
            if db.scalar(select(m.GradeItem.id).where(m.GradeItem.category_id == category_id).limit(1)):
                raise conflict(f"Move the items out of “{row.name}” before deleting it.")
            db.delete(row)
    db.flush()
    for position, data in enumerate(body.categories):
        row = rows.get(data.id) if data.id else None  # type: ignore[assignment]
        row = row or m.GradeCategory(course_id=course_id)
        row.name, row.weight, row.drop_lowest, row.position = data.name, data.weight, data.drop_lowest, position
        db.add(row)
    db.flush()
    audit(db, ctx, "lms.gradebook", "courses", course.id, summary=f"Changed grading rules for {course.title}")
    return gradebook.book(db, course, _people(db, course))


@router.post("/courses/{course_id}/gradebook/items", status_code=201, dependencies=GRADE)
def add_item(course_id: uuid.UUID, body: ItemBody, db: Db, ctx: Member) -> dict[str, Any]:
    courses.need_own(db, ctx, course_id)
    category = db.get(m.GradeCategory, body.category_id)
    if category is None or category.course_id != course_id:
        raise invalid("Choose a category of this course.", category_id="Not found.")
    item = m.GradeItem(course_id=course_id, source="manual", **body.model_dump())
    db.add(item)
    db.flush()
    return row_dict(item)


@router.put("/gradebook-items/{item_id}/grade", dependencies=GRADE)
def set_cell(item_id: uuid.UUID, body: CellBody, db: Db, ctx: Member) -> dict[str, Any]:
    item = gradebook.need_item(db, item_id)
    course = courses.need_own(db, ctx, item.course_id)
    if body.student_id not in courses.student_ids(db, course):
        raise not_found("Student in this course")
    if body.marks is not None and body.marks > item.max_marks:
        raise invalid(f"Marks must be from 0 to {item.max_marks:g}.", marks="Outside the allowed range.")
    grade = gradebook.set_grade(db, item, body.student_id, body.marks, body.feedback)
    grade.is_excused = body.is_excused
    audit(db, ctx, "lms.grade_cell", "grades", grade.id, summary=f"Set a grade in {item.title}")
    db.flush()
    return row_dict(grade)


# Discussions -----------------------------------------------------------------------------------------------

def _may_join(db: Session, ctx: Ctx, course_id: uuid.UUID) -> tuple[m.Course, bool]:
    """The course, and whether this person takes part as staff."""
    if ctx.student_id:
        return courses.need_student_course(db, ctx.student_id, course_id), False
    ctx.need("lms.read")
    return courses.need_own(db, ctx, course_id), True


@router.get("/courses/{course_id}/discussions")
def discussions(course_id: uuid.UUID, db: Db, ctx: Member, kind: str = "") -> list[dict[str, Any]]:
    _, staff = _may_join(db, ctx, course_id)
    query = select(m.Discussion).where(m.Discussion.course_id == course_id)
    if not staff:
        query = query.where(m.Discussion.is_hidden.is_(False))
    if kind:
        query = query.where(m.Discussion.kind == kind)
    return [row_dict(d) for d in db.scalars(query.order_by(m.Discussion.is_pinned.desc(), m.Discussion.last_post_at.desc()).limit(200))]


@router.post("/courses/{course_id}/discussions", status_code=201)
def start_discussion(course_id: uuid.UUID, body: ThreadBody, db: Db, ctx: Member) -> dict[str, Any]:
    cache.limit("discussion", str(ctx.user_id), 20, 600)
    course, staff = _may_join(db, ctx, course_id)
    if body.lesson_id and ((lesson := db.get(m.Lesson, body.lesson_id)) is None or lesson.course_id != course_id):
        raise invalid("Choose a lesson of this course.", lesson_id="Not found.")
    row = m.Discussion(course_id=course_id, author_id=ctx.user_id, author_name=ctx.name, author_is_staff=staff, last_post_at=datetime.now(UTC), **body.model_dump())
    db.add(row)
    db.flush()
    if not staff and course.teacher_id:
        teacher = db.scalar(select(Employee.user_id).where(Employee.id == course.teacher_id))
        notify(db, [teacher], "message", f"{'Question' if body.kind == 'doubt' else 'Discussion'} in {course.title}: {body.title}", body.body[:200], f"/app/courses/{course.id}?tab=discussions")
    return row_dict(row)


def _thread(db: Session, ctx: Ctx, discussion_id: uuid.UUID) -> tuple[m.Discussion, bool]:
    row = db.get(m.Discussion, discussion_id)
    if row is None:
        raise not_found("Discussion")
    _, staff = _may_join(db, ctx, row.course_id)
    if row.is_hidden and not staff:
        raise not_found("Discussion")
    return row, staff


@router.get("/discussions/{discussion_id}")
def read_discussion(discussion_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    row, staff = _thread(db, ctx, discussion_id)
    query = select(m.DiscussionPost).where(m.DiscussionPost.discussion_id == row.id)
    return row_dict(row) | {"posts": [row_dict(p) for p in db.scalars((query if staff else query.where(m.DiscussionPost.is_hidden.is_(False))).order_by(m.DiscussionPost.created_at))]}


@router.post("/discussions/{discussion_id}/posts", status_code=201)
def reply(discussion_id: uuid.UUID, body: PostBody, db: Db, ctx: Member) -> dict[str, Any]:
    cache.limit("discussion", str(ctx.user_id), 20, 600)
    row, staff = _thread(db, ctx, discussion_id)
    if row.status == "closed":
        raise conflict("This discussion is closed.")
    post = m.DiscussionPost(discussion_id=row.id, author_id=ctx.user_id, author_name=ctx.name, author_is_staff=staff, body=body.body, is_answer=staff and row.kind == "doubt")
    db.add(post)
    row.replies, row.last_post_at = row.replies + 1, datetime.now(UTC)
    if post.is_answer:
        row.status = "answered"
    db.flush()
    if row.author_id != ctx.user_id:
        notify(db, [row.author_id], "message", f"{ctx.name} replied to “{row.title}”", body.body[:200], f"/learn/courses/{row.course_id}?tab=discussions" if not row.author_is_staff else f"/app/courses/{row.course_id}?tab=discussions")
    return row_dict(post)


@router.patch("/discussions/{discussion_id}", dependencies=[require("lms.moderate")])
def moderate(discussion_id: uuid.UUID, body: Moderate, db: Db, ctx: Member) -> dict[str, Any]:
    row, _ = _thread(db, ctx, discussion_id)
    for name, value in body.model_dump(exclude_none=True).items():
        setattr(row, name, value)
    audit(db, ctx, "lms.moderate", "discussions", row.id, summary=f"Moderated “{row.title}”")
    db.flush()
    return row_dict(row)


@router.patch("/discussion-posts/{post_id}", dependencies=[require("lms.moderate")])
def moderate_post(post_id: uuid.UUID, body: Moderate, db: Db, ctx: Member) -> dict[str, Any]:
    post = db.get(m.DiscussionPost, post_id)
    if post is None:
        raise not_found("Reply")
    _thread(db, ctx, post.discussion_id)
    if body.is_hidden is not None:
        post.is_hidden = body.is_hidden
    audit(db, ctx, "lms.moderate", "discussion_posts", post.id, summary="Hid a reply" if post.is_hidden else "Showed a reply")
    db.flush()
    return row_dict(post)


# The student's side ----------------------------------------------------------------------------------------

def _student(ctx: Ctx) -> uuid.UUID:
    if ctx.student_id is None:
        raise forbidden("This page is for students.")
    if "lms" not in ctx.features:
        raise forbidden("Learning is not part of this school's plan.")
    return ctx.student_id


class AnswerBody(Body):
    response: dict[str, Any]


class SubmitBody(Body):
    body: Annotated[str, Field(max_length=50_000)] = ""
    file_ids: Annotated[list[uuid.UUID], Field(max_length=10)] = []
    final: bool = True


@router.get("/learn/courses", tags=["Student learning"])
def my_courses(db: Db, ctx: Member) -> list[dict[str, Any]]:
    student_id = _student(ctx)
    rows = courses.courses_of_student(db, student_id)
    return [c | {"progress": courses.progress_of(db, o.id, [student_id])[student_id]} for c, o in zip(courses.describe_courses(db, rows), rows, strict=True)]


@router.get("/learn/courses/{course_id}", tags=["Student learning"])
def my_course(course_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    student_id = _student(ctx)
    course = courses.need_student_course(db, student_id, course_id)
    tests = []
    for quiz in db.scalars(select(m.Quiz).where(m.Quiz.course_id == course_id, m.Quiz.status != "draft", m.Quiz.deleted_at.is_(None)).order_by(m.Quiz.opens_at.nulls_first(), m.Quiz.created_at)):
        state = quizzes.availability(db, quiz, student_id)
        tests.append(_quiz_card(db, quiz, state, student_id))
    return courses.describe_courses(db, [course])[0] | {"units": courses.outline(db, course, student_id), "progress": courses.progress_of(db, course_id, [student_id])[student_id], "quizzes": tests}


def _quiz_card(db: Session, quiz: m.Quiz, state: dict[str, Any], student_id: uuid.UUID) -> dict[str, Any]:
    visible = quizzes.results_visible(quiz)
    final = quizzes.final_score(db, quiz, student_id) if visible else None
    rows = list(db.scalars(select(m.QuizQuestion).where(m.QuizQuestion.quiz_id == quiz.id)))
    return {"id": quiz.id, "course_id": quiz.course_id, "title": quiz.title, "kind": quiz.kind, "instructions": quiz.instructions, "opens_at": quiz.opens_at, "closes_at": quiz.closes_at, "minutes": quiz.minutes,
            "questions": quiz.draw_count or len(rows), "max_marks": float(quizzes.quiz_max(quiz, rows)), "negative_percent": quiz.negative_percent, "attempts_allowed": quiz.attempts_allowed, "attempts_left": state["left"],
            "can_start": state["can_start"], "reason": state["reason"], "running": state["running"].id if state["running"] else None, "final": float(final) if final is not None else None, "results_visible": visible,
            "attempts": [{"id": a.id, "number": a.number, "status": a.status, "submitted_at": a.submitted_at, "score": float(a.score) if visible and a.score is not None else None} for a in state["attempts"] if a.status != "in_progress"]}


@router.get("/learn/lessons/{lesson_id}", tags=["Student learning"])
def open_lesson(lesson_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    lesson, progress = courses.open_lesson(db, _student(ctx), lesson_id)
    file = db.get(FileObject, lesson.file_id) if lesson.file_id else None
    return row_dict(lesson) | {"done": progress.completed_at is not None, "file": {"id": file.id, "name": file.name, "mime": file.mime} if file else None,
                               "files": attachments(db, "lessons", [lesson.id]).get(lesson.id, [])}


@router.post("/learn/lessons/{lesson_id}/complete", tags=["Student learning"])
def complete_lesson(lesson_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return courses.complete_lesson(db, _student(ctx), lesson_id)


@router.get("/learn/assignments", tags=["Student learning"])
def my_assignments(db: Db, ctx: Member) -> list[dict[str, Any]]:
    return assignments.for_student(db, _student(ctx))


@router.post("/learn/assignments/{assignment_id}/submit", tags=["Student learning"])
def submit_assignment(assignment_id: uuid.UUID, body: SubmitBody, db: Db, ctx: Member) -> dict[str, Any]:
    _student(ctx)
    return assignments.submit(db, ctx, assignment_id, body.body, body.file_ids, body.final)


@router.get("/learn/quizzes/{quiz_id}", tags=["Student learning"])
def my_quiz(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    student_id = _student(ctx)
    quiz = quizzes.need_quiz(db, quiz_id)
    course = courses.need_student_course(db, student_id, quiz.course_id)
    if quiz.status == "draft":
        raise not_found("Quiz")
    return _quiz_card(db, quiz, quizzes.availability(db, quiz, student_id), student_id) | {"course": course.title}


@router.post("/learn/quizzes/{quiz_id}/start", tags=["Student learning"])
def start_quiz(quiz_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return quizzes.paper(db, quizzes.start(db, _student(ctx), quiz_id))


@router.get("/learn/attempts/{attempt_id}", tags=["Student learning"])
def resume_attempt(attempt_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    attempt = quizzes.need_attempt(db, attempt_id, _student(ctx), lock=True)
    if attempt.status == "in_progress" and attempt.deadline_at and attempt.deadline_at < datetime.now(UTC):
        quizzes.finish(db, attempt, auto=True)
    if attempt.status == "in_progress":
        return {"open": True, "paper": quizzes.paper(db, attempt)}
    return {"open": False, "result": quizzes.result(db, attempt)}


@router.put("/learn/attempts/{attempt_id}/answers/{question_id}", tags=["Student learning"])
def save_answer(attempt_id: uuid.UUID, question_id: uuid.UUID, body: AnswerBody, db: Db, ctx: Member) -> dict[str, Any]:
    return quizzes.save_answer(db, _student(ctx), attempt_id, question_id, body.response)


@router.post("/learn/attempts/{attempt_id}/submit", tags=["Student learning"])
def submit_attempt(attempt_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    attempt = quizzes.need_attempt(db, attempt_id, _student(ctx), lock=True)
    late = attempt.deadline_at is not None and datetime.now(UTC) > attempt.deadline_at + quizzes.GRACE
    return quizzes.result(db, quizzes.finish(db, attempt, auto=late))


@router.get("/learn/grades", tags=["Student learning"])
def my_grades(db: Db, ctx: Member) -> list[dict[str, Any]]:
    student_id = _student(ctx)
    return [grades_for(db, course, student_id) for course in courses.courses_of_student(db, student_id)]


def grades_for(db: Session, course: m.Course, student_id: uuid.UUID) -> dict[str, Any]:
    """One student's gradebook. Marks for quizzes whose results are still hidden are left out."""
    data = gradebook.book(db, course, [{"id": student_id}])
    hidden = {q.id for q in db.scalars(select(m.Quiz).where(m.Quiz.course_id == course.id)) if not quizzes.results_visible(q)}
    own = data["students"][0]
    concealed = {str(i["id"]) for i in data["items"] if i["source"] == "quiz" and i["source_id"] in hidden}
    waiting = bool(concealed & set(own["grades"]))
    return {"course_id": course.id, "course": course.title, "total": None if waiting else own["total"], "letter": None if waiting else own["letter"], "categories": data["categories"],
            "items": [i | {"grade": own["grades"].get(str(i["id"])) if str(i["id"]) not in concealed else None, "hidden": str(i["id"]) in concealed} for i in data["items"]]}
