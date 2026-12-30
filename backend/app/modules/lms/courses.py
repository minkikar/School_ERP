import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import Ctx
from app.core.crud import row_dict
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics.models import SchoolClass, Section, Subject, TeachingAssignment
from app.modules.academics.service import assigned_sections, current_year
from app.modules.lms.models import (
    Assignment,
    Course,
    CourseEnrolment,
    CourseUnit,
    GradeCategory,
    Lesson,
    LessonProgress,
    Quiz,
    QuizAttempt,
    Submission,
)
from app.modules.people.models import Employee, Enrolment, Student

DEFAULT_CATEGORIES = (("Assignments", 40), ("Quizzes", 30), ("Tests", 30))


def need_course(db: Session, course_id: uuid.UUID) -> Course:
    course = db.get(Course, course_id)
    if course is None or course.deleted_at:
        raise not_found("Course")
    return course


def teaches_course(db: Session, ctx: Ctx, course: Course) -> bool:
    """School-wide roles, the course's own teacher, or anyone teaching its subject to one of its sections."""
    if ctx.scope == "school":
        return True
    if ctx.employee_id is None:
        return False
    if course.teacher_id == ctx.employee_id:
        return True
    return db.scalar(select(TeachingAssignment.id).where(
        TeachingAssignment.academic_year_id == course.academic_year_id, TeachingAssignment.employee_id == ctx.employee_id, TeachingAssignment.subject_id == course.subject_id,
        TeachingAssignment.section_id.in_([uuid.UUID(s) for s in course.section_ids])).limit(1)) is not None


def need_own(db: Session, ctx: Ctx, course_id: uuid.UUID) -> Course:
    course = need_course(db, course_id)
    if not teaches_course(db, ctx, course):
        raise forbidden("This course belongs to another teacher.")
    return course


def check_course(db: Session, ctx: Ctx, values: dict[str, Any]) -> None:
    sections = values.get("section_ids") or []
    if values["audience"] == "section" and not sections:
        raise invalid("Choose at least one section.", section_ids="This is required.")
    rows = {s.id: s for s in db.scalars(select(Section).where(Section.id.in_(sections)))}
    if len(rows) != len(set(sections)):
        raise invalid("Choose sections from the list.", section_ids="Not found.")
    if values.get("class_id") and any(s.class_id != values["class_id"] for s in rows.values()):
        raise invalid("Those sections belong to another class.", section_ids="Wrong class.")
    if ctx.scope != "school" and set(sections) - assigned_sections(db, ctx.employee_id):
        raise forbidden("You can only create courses for sections you teach.")


def create_course(db: Session, ctx: Ctx, values: dict[str, Any]) -> Course:
    check_course(db, ctx, values)
    values["section_ids"] = [str(s) for s in values["section_ids"]]
    values["teacher_id"] = values.get("teacher_id") or ctx.employee_id
    course = Course(academic_year_id=current_year(db).id, **values)
    db.add(course)
    db.flush()
    db.add_all(GradeCategory(course_id=course.id, name=name, weight=weight, position=i) for i, (name, weight) in enumerate(DEFAULT_CATEGORIES))
    db.flush()
    return course


def student_ids(db: Session, course: Course) -> set[uuid.UUID]:
    """Section courses follow the class list, so a student who joins mid-year sees the course at once."""
    if course.audience == "section":
        return set(db.scalars(select(Enrolment.student_id).where(Enrolment.academic_year_id == course.academic_year_id, Enrolment.status == "enrolled",
                                                                 Enrolment.section_id.in_([uuid.UUID(s) for s in course.section_ids]))))
    return set(db.scalars(select(CourseEnrolment.student_id).where(CourseEnrolment.course_id == course.id, CourseEnrolment.status != "removed")))


def is_student_of(db: Session, course: Course, student_id: uuid.UUID) -> bool:
    if course.audience == "section":
        section = db.scalar(select(Enrolment.section_id).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == course.academic_year_id, Enrolment.status == "enrolled"))
        return str(section) in course.section_ids
    return db.scalar(select(CourseEnrolment.id).where(CourseEnrolment.course_id == course.id, CourseEnrolment.student_id == student_id, CourseEnrolment.status != "removed")) is not None


def courses_of_student(db: Session, student_id: uuid.UUID) -> list[Course]:
    year = current_year(db)
    section = db.scalar(select(Enrolment.section_id).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled"))
    chosen = select(CourseEnrolment.course_id).where(CourseEnrolment.student_id == student_id, CourseEnrolment.status != "removed")
    query = select(Course).where(Course.academic_year_id == year.id, Course.status == "published", Course.deleted_at.is_(None),
                                 ((Course.audience == "section") & Course.section_ids.contains([str(section)])) | ((Course.audience == "selected") & Course.id.in_(chosen)))
    return list(db.scalars(query.order_by(Course.title)))


def need_student_course(db: Session, student_id: uuid.UUID | None, course_id: uuid.UUID) -> Course:
    course = need_course(db, course_id)
    if student_id is None or course.status != "published" or not is_student_of(db, course, student_id):
        raise not_found("Course")
    return course


def describe_courses(db: Session, courses: list[Course]) -> list[dict[str, Any]]:
    subjects = {s.id: s for s in db.scalars(select(Subject))}
    classes = dict(db.execute(select(SchoolClass.id, SchoolClass.name)).tuples().all())
    sections = dict(db.execute(select(Section.id, Section.name)).tuples().all())
    teachers = dict(db.execute(select(Employee.id, Employee.full_name).where(Employee.id.in_([c.teacher_id for c in courses if c.teacher_id]))).tuples().all())
    lessons = dict(db.execute(select(Lesson.course_id, func.count()).where(Lesson.is_published).group_by(Lesson.course_id)).tuples().all())
    return [row_dict(c) | {"subject": subjects[c.subject_id].name if c.subject_id else None, "color": subjects[c.subject_id].color if c.subject_id else "#5B6B62",
                           "class": classes.get(c.class_id) if c.class_id else None, "sections": [sections[uuid.UUID(s)] for s in c.section_ids if uuid.UUID(s) in sections],
                           "teacher": teachers.get(c.teacher_id) if c.teacher_id else None, "lessons": lessons.get(c.id, 0)} for c in courses]


def outline(db: Session, course: Course, student_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """Units and lessons in order. For a student, each lesson says whether it is open, done or locked."""
    query = select(Lesson).where(Lesson.course_id == course.id).order_by(Lesson.position)
    lessons = list(db.scalars(query.where(Lesson.is_published) if student_id else query))
    done: set[uuid.UUID] = set()
    if student_id:
        done = set(db.scalars(select(LessonProgress.lesson_id).where(LessonProgress.student_id == student_id, LessonProgress.completed_at.is_not(None), LessonProgress.lesson_id.in_([x.id for x in lessons]))))
    titles = {x.id: x.title for x in lessons}
    grouped: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for lesson in lessons:
        locked = bool(student_id and lesson.prerequisite_id and lesson.prerequisite_id in titles and lesson.prerequisite_id not in done)
        item = {"id": lesson.id, "title": lesson.title, "kind": lesson.kind, "minutes": lesson.minutes, "position": lesson.position, "prerequisite_id": lesson.prerequisite_id,
                "prerequisite": titles.get(lesson.prerequisite_id) if lesson.prerequisite_id else None, "is_published": lesson.is_published}
        if student_id:
            item |= {"state": "done" if lesson.id in done else ("locked" if locked else "open")}
        else:
            item |= {"body": lesson.body, "url": lesson.url, "file_id": lesson.file_id}
        grouped[lesson.unit_id].append(item)
    units = db.scalars(select(CourseUnit).where(CourseUnit.course_id == course.id).order_by(CourseUnit.position, CourseUnit.created_at))
    return [{"id": u.id, "title": u.title, "position": u.position, "lessons": grouped[u.id]} for u in units if not student_id or grouped[u.id]]


def check_prerequisite(db: Session, lesson: Lesson) -> None:
    """The earlier lesson must be in the same course, and the chain must not loop back."""
    seen, current = {lesson.id}, lesson.prerequisite_id
    while current:
        if current in seen:
            raise invalid("These lessons would each wait for the other.", prerequisite_id="Creates a loop.")
        seen.add(current)
        earlier = db.get(Lesson, current)
        if earlier is None or earlier.course_id != lesson.course_id:
            raise invalid("Choose a lesson from this course.", prerequisite_id="Not in this course.")
        current = earlier.prerequisite_id


def open_lesson(db: Session, student_id: uuid.UUID, lesson_id: uuid.UUID) -> tuple[Lesson, LessonProgress]:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None or not lesson.is_published:
        raise not_found("Lesson")
    need_student_course(db, student_id, lesson.course_id)
    if lesson.prerequisite_id:
        earlier = db.get(Lesson, lesson.prerequisite_id)
        finished = db.scalar(select(LessonProgress.id).where(LessonProgress.lesson_id == lesson.prerequisite_id, LessonProgress.student_id == student_id, LessonProgress.completed_at.is_not(None)))
        if earlier and earlier.is_published and not finished:
            raise forbidden(f"Finish “{earlier.title}” first.")
    progress = db.scalars(select(LessonProgress).where(LessonProgress.lesson_id == lesson_id, LessonProgress.student_id == student_id)).first()
    if progress is None:
        progress = LessonProgress(lesson_id=lesson_id, student_id=student_id, opened_at=datetime.now(UTC))
        db.add(progress)
    track(db, lesson.course_id, student_id).last_seen_at = datetime.now(UTC)
    db.flush()
    return lesson, progress


def track(db: Session, course_id: uuid.UUID, student_id: uuid.UUID) -> CourseEnrolment:
    row = db.scalars(select(CourseEnrolment).where(CourseEnrolment.course_id == course_id, CourseEnrolment.student_id == student_id)).first()
    if row is None:
        row = CourseEnrolment(course_id=course_id, student_id=student_id, status="active")
        db.add(row)
        db.flush()
    return row


def complete_lesson(db: Session, student_id: uuid.UUID, lesson_id: uuid.UUID) -> dict[str, Any]:
    lesson, progress = open_lesson(db, student_id, lesson_id)
    progress.completed_at = progress.completed_at or datetime.now(UTC)
    db.flush()
    state = progress_of(db, lesson.course_id, [student_id])[student_id]
    if state["percent"] == 100:
        row = track(db, lesson.course_id, student_id)
        if row.status == "active":
            row.status, row.completed_at = "completed", datetime.now(UTC)
    return state


def progress_of(db: Session, course_id: uuid.UUID, students: Any) -> dict[uuid.UUID, dict[str, int]]:
    total = db.scalar(select(func.count(Lesson.id)).where(Lesson.course_id == course_id, Lesson.is_published)) or 0
    done = dict(db.execute(select(LessonProgress.student_id, func.count()).join(Lesson, Lesson.id == LessonProgress.lesson_id).where(
        Lesson.course_id == course_id, Lesson.is_published, LessonProgress.completed_at.is_not(None), LessonProgress.student_id.in_(set(students))).group_by(LessonProgress.student_id)).tuples().all())
    return {s: {"done": done.get(s, 0), "total": total, "percent": round(done.get(s, 0) * 100 / total) if total else 0} for s in students}


def analytics(db: Session, course: Course) -> dict[str, Any]:
    """Progress of every student, with plain reasons why someone may need help."""
    from app.modules.lms.gradebook import totals

    ids = student_ids(db, course)
    people = {s.id: s for s in db.execute(select(Student.id, Student.full_name, Enrolment.roll_no, Section.name.label("section")).join(Enrolment, Enrolment.student_id == Student.id)
              .join(Section, Section.id == Enrolment.section_id).where(Student.id.in_(ids), Enrolment.academic_year_id == course.academic_year_id))}
    lessons, marks = progress_of(db, course.id, ids), totals(db, course, ids)
    now = datetime.now(UTC)
    due = set(db.scalars(select(Assignment.id).where(Assignment.course_id == course.id, Assignment.status != "draft", Assignment.deleted_at.is_(None), Assignment.due_at < now)))
    handed: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for student_id, assignment_id in db.execute(select(Submission.student_id, Submission.assignment_id).where(Submission.assignment_id.in_(due), Submission.status != "draft")):
        handed[student_id].add(assignment_id)
    quizzes = list(db.scalars(select(Quiz.id).where(Quiz.course_id == course.id, Quiz.deleted_at.is_(None), Quiz.status != "draft")))
    taken: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for student_id, quiz_id in db.execute(select(QuizAttempt.student_id, QuizAttempt.quiz_id).where(QuizAttempt.quiz_id.in_(quizzes), QuizAttempt.status != "in_progress")):
        taken[student_id].add(quiz_id)
    class_progress = sum(p["percent"] for p in lessons.values()) / len(lessons) if lessons else 0
    rows = []
    for student_id, person in people.items():
        missing, grade, progress = len(due - handed[student_id]), marks.get(student_id), lessons[student_id]["percent"]
        reasons = []
        if missing >= 2:
            reasons.append(f"{missing} assignments not handed in")
        if grade is not None and grade < 40:
            reasons.append(f"Average is {grade:g}%")
        if class_progress >= 30 and progress < class_progress / 2:
            reasons.append(f"{progress}% of lessons done; the class average is {round(class_progress)}%")
        rows.append({"id": student_id, "name": person.full_name, "section": person.section, "roll_no": person.roll_no, "progress": progress, "missing": missing, "handed_in": len(handed[student_id]),
                     "quizzes_taken": len(taken[student_id]), "grade": grade, "needs_support": bool(reasons), "reasons": reasons})
    graded = [r["grade"] for r in rows if r["grade"] is not None]
    return {"students": sorted(rows, key=lambda r: (not r["needs_support"], r["name"])), "average_progress": round(class_progress), "average_grade": round(sum(graded) / len(graded), 1) if graded else None,
            "assignments_due": len(due), "quizzes": len(quizzes), "handed_in_percent": round(sum(r["handed_in"] for r in rows) * 100 / (len(due) * len(rows))) if due and rows else None,
            "support": sum(r["needs_support"] for r in rows)}


def ready_to_publish(db: Session, course: Course) -> None:
    if not db.scalar(select(func.count(Lesson.id)).where(Lesson.course_id == course.id, Lesson.is_published)):
        raise conflict("Add at least one lesson before publishing the course.")
