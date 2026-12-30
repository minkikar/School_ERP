import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Index, Integer, Numeric, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import SoftDelete, TenantEntity, choice, fk, json_col, long_text, moment, string

Marks = Numeric(7, 2)


class Course(TenantEntity, SoftDelete):
    __tablename__ = "courses"

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    title: Mapped[str] = string(160)
    summary: Mapped[str] = long_text(null=False, default="")
    category: Mapped[str] = choice("subject", "revision", "skill", "club", "staff_training", default="subject")
    subject_id: Mapped[uuid.UUID | None] = fk("subjects", null=True)
    class_id: Mapped[uuid.UUID | None] = fk("classes", null=True)
    teacher_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    status: Mapped[str] = choice("draft", "published", "archived", default="draft", index=True)
    # section: everyone in the listed sections. selected: only students enrolled by hand.
    audience: Mapped[str] = choice("section", "selected", default="section")
    section_ids: Mapped[list[str]] = json_col(list)
    drop_lowest_note: Mapped[str] = string(200, default="")


class CourseEnrolment(TenantEntity):
    __tablename__ = "course_enrolments"
    __table_args__ = (UniqueConstraint("course_id", "student_id"),)

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    status: Mapped[str] = choice("active", "completed", "removed", default="active")
    completed_at: Mapped[dt.datetime | None] = moment()
    last_seen_at: Mapped[dt.datetime | None] = moment()


class CourseUnit(TenantEntity):
    __tablename__ = "course_units"

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    title: Mapped[str] = string(160)
    position: Mapped[int] = mapped_column(Integer, default=0)


class Lesson(TenantEntity):
    __tablename__ = "lessons"

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    unit_id: Mapped[uuid.UUID] = fk("course_units", ondelete="CASCADE")
    title: Mapped[str] = string(200)
    kind: Mapped[str] = choice("text", "video", "document", "link", default="text")
    body: Mapped[str] = long_text(null=False, default="")
    url: Mapped[str] = string(500, default="")
    file_id: Mapped[uuid.UUID | None] = fk("files", null=True)
    minutes: Mapped[int] = mapped_column(Integer, default=10)
    position: Mapped[int] = mapped_column(Integer, default=0)
    prerequisite_id: Mapped[uuid.UUID | None] = fk("lessons", null=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)


class LessonProgress(TenantEntity):
    __tablename__ = "lesson_progress"
    __table_args__ = (UniqueConstraint("lesson_id", "student_id"),)

    lesson_id: Mapped[uuid.UUID] = fk("lessons", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    opened_at: Mapped[dt.datetime] = moment(null=False)
    completed_at: Mapped[dt.datetime | None] = moment()


class Assignment(TenantEntity, SoftDelete):
    """Homework and assignments. Homework may belong to a section without a course."""

    __tablename__ = "assignments"

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    kind: Mapped[str] = choice("homework", "assignment", "project", default="assignment")
    course_id: Mapped[uuid.UUID | None] = fk("courses", null=True, ondelete="CASCADE")
    section_ids: Mapped[list[str]] = json_col(list)
    subject_id: Mapped[uuid.UUID | None] = fk("subjects", null=True)
    teacher_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    title: Mapped[str] = string(200)
    instructions: Mapped[str] = long_text(null=False, default="")
    max_marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(10))
    due_at: Mapped[dt.datetime | None] = moment(index=True)
    allow_late: Mapped[bool] = mapped_column(Boolean, default=True)
    late_penalty_percent: Mapped[int] = mapped_column(Integer, default=0)
    allow_resubmission: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = choice("draft", "published", "closed", default="draft", index=True)
    published_at: Mapped[dt.datetime | None] = moment()


class Submission(TenantEntity):
    """Each attempt is its own row, so earlier work and feedback are kept."""

    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("assignment_id", "student_id", "attempt"),)

    assignment_id: Mapped[uuid.UUID] = fk("assignments", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    body: Mapped[str] = long_text(null=False, default="")
    status: Mapped[str] = choice("draft", "submitted", "graded", "returned", default="draft", index=True)
    submitted_at: Mapped[dt.datetime | None] = moment()
    is_late: Mapped[bool] = mapped_column(Boolean, default=False)
    marks: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    penalty: Mapped[Decimal] = mapped_column(Marks, default=Decimal(0))
    feedback: Mapped[str] = long_text(null=False, default="")
    graded_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    graded_at: Mapped[dt.datetime | None] = moment()


class QuestionBank(TenantEntity):
    __tablename__ = "question_banks"

    name: Mapped[str] = string(160)
    subject_id: Mapped[uuid.UUID | None] = fk("subjects", null=True)
    class_id: Mapped[uuid.UUID | None] = fk("classes", null=True)
    description: Mapped[str] = string(300, default="")


QUESTION_KINDS = ("single", "multiple", "true_false", "fill_blank", "matching", "short", "long")


class Question(TenantEntity, SoftDelete):
    """``options`` is what students see. ``answer`` never leaves the server while an attempt is open."""

    __tablename__ = "questions"

    bank_id: Mapped[uuid.UUID] = fk("question_banks", ondelete="CASCADE")
    kind: Mapped[str] = choice(*QUESTION_KINDS, default="single")
    prompt: Mapped[str] = long_text(null=False)
    options: Mapped[dict[str, Any]] = json_col()
    answer: Mapped[dict[str, Any]] = json_col()
    marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(1))
    difficulty: Mapped[str] = choice("easy", "medium", "hard", default="medium", index=True)
    topic: Mapped[str] = string(120, default="")
    explanation: Mapped[str] = long_text(null=False, default="")


class Quiz(TenantEntity, SoftDelete):
    """A quiz or an online examination."""

    __tablename__ = "quizzes"

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    title: Mapped[str] = string(200)
    kind: Mapped[str] = choice("quiz", "online_exam", default="quiz")
    instructions: Mapped[str] = long_text(null=False, default="")
    opens_at: Mapped[dt.datetime | None] = moment()
    closes_at: Mapped[dt.datetime | None] = moment()
    minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempts_allowed: Mapped[int] = mapped_column(Integer, default=1)
    scoring: Mapped[str] = choice("highest", "average", "first", "last", default="highest")
    shuffle_questions: Mapped[bool] = mapped_column(Boolean, default=False)
    shuffle_options: Mapped[bool] = mapped_column(Boolean, default=False)
    # Percent of a question's marks taken off for a wrong objective answer.
    negative_percent: Mapped[int] = mapped_column(Integer, default=0)
    pass_percent: Mapped[int] = mapped_column(Integer, default=33)
    # Draw this many at random from the listed questions; null means use all of them.
    draw_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    results: Mapped[str] = choice("immediately", "after_close", "when_released", default="immediately")
    results_released: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = choice("draft", "published", "closed", default="draft", index=True)


class QuizQuestion(TenantEntity):
    __tablename__ = "quiz_questions"
    __table_args__ = (UniqueConstraint("quiz_id", "question_id"),)

    quiz_id: Mapped[uuid.UUID] = fk("quizzes", ondelete="CASCADE")
    question_id: Mapped[uuid.UUID] = fk("questions")
    marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(1))
    position: Mapped[int] = mapped_column(Integer, default=0)


class QuizAttempt(TenantEntity):
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        UniqueConstraint("quiz_id", "student_id", "number"),
        Index("uq_quiz_attempts_open", "quiz_id", "student_id", unique=True,
              postgresql_where=text("status = 'in_progress'")),
    )

    quiz_id: Mapped[uuid.UUID] = fk("quizzes", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    number: Mapped[int] = mapped_column(Integer, default=1)
    started_at: Mapped[dt.datetime] = moment(null=False)
    # Fixed when the attempt starts. The browser's clock is never trusted.
    deadline_at: Mapped[dt.datetime | None] = moment(index=True)
    submitted_at: Mapped[dt.datetime | None] = moment()
    status: Mapped[str] = choice("in_progress", "submitted", "graded", default="in_progress", index=True)
    auto_submitted: Mapped[bool] = mapped_column(Boolean, default=False)
    # Question order and option order drawn for this attempt.
    layout: Mapped[list[dict[str, Any]]] = json_col(list)
    score: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    max_marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(0))


class QuizAnswer(TenantEntity):
    __tablename__ = "quiz_answers"
    __table_args__ = (UniqueConstraint("attempt_id", "question_id"),)

    attempt_id: Mapped[uuid.UUID] = fk("quiz_attempts", ondelete="CASCADE")
    question_id: Mapped[uuid.UUID] = fk("questions")
    response: Mapped[dict[str, Any]] = json_col()
    saved_at: Mapped[dt.datetime] = moment(null=False)
    marks: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    feedback: Mapped[str] = string(600, default="")


class GradeCategory(TenantEntity):
    __tablename__ = "grade_categories"
    __table_args__ = (UniqueConstraint("course_id", "name"),)

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    name: Mapped[str] = string(80)
    weight: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(100))
    drop_lowest: Mapped[int] = mapped_column(Integer, default=0)
    position: Mapped[int] = mapped_column(Integer, default=0)


class GradeItem(TenantEntity):
    __tablename__ = "grade_items"

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    category_id: Mapped[uuid.UUID] = fk("grade_categories", ondelete="CASCADE")
    title: Mapped[str] = string(200)
    source: Mapped[str] = choice("assignment", "quiz", "exam", "manual", default="manual")
    source_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    max_marks: Mapped[Decimal] = mapped_column(Marks, default=Decimal(100))
    never_drop: Mapped[bool] = mapped_column(Boolean, default=False)


class Grade(TenantEntity):
    __tablename__ = "grades"
    __table_args__ = (UniqueConstraint("item_id", "student_id"),)

    item_id: Mapped[uuid.UUID] = fk("grade_items", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    marks: Mapped[Decimal | None] = mapped_column(Marks, nullable=True)
    is_excused: Mapped[bool] = mapped_column(Boolean, default=False)
    feedback: Mapped[str] = string(600, default="")


class Discussion(TenantEntity):
    __tablename__ = "discussions"

    course_id: Mapped[uuid.UUID] = fk("courses", ondelete="CASCADE")
    lesson_id: Mapped[uuid.UUID | None] = fk("lessons", null=True)
    kind: Mapped[str] = choice("discussion", "doubt", default="discussion", index=True)
    title: Mapped[str] = string(200)
    body: Mapped[str] = long_text(null=False)
    author_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    author_name: Mapped[str] = string(160)
    author_is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = choice("open", "answered", "closed", default="open")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    replies: Mapped[int] = mapped_column(Integer, default=0)
    last_post_at: Mapped[dt.datetime | None] = moment(index=True)


class DiscussionPost(TenantEntity):
    __tablename__ = "discussion_posts"

    discussion_id: Mapped[uuid.UUID] = fk("discussions", ondelete="CASCADE")
    author_id: Mapped[uuid.UUID | None] = fk("users", null=True)
    author_name: Mapped[str] = string(160)
    author_is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = long_text(null=False)
    is_answer: Mapped[bool] = mapped_column(Boolean, default=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
