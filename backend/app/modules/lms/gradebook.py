import uuid
from collections import defaultdict
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.lms.models import Course, Grade, GradeCategory, GradeItem


def item_for(db: Session, course_id: uuid.UUID, source: str, source_id: uuid.UUID, title: str, maximum: Decimal) -> GradeItem:
    """The gradebook column for an assignment or quiz, created the first time it is needed."""
    item = db.scalars(select(GradeItem).where(GradeItem.source == source, GradeItem.source_id == source_id)).first()
    if item is None:
        wanted = {"assignment": "Assignments", "quiz": "Quizzes", "exam": "Tests"}[source]
        categories = list(db.scalars(select(GradeCategory).where(GradeCategory.course_id == course_id).order_by(GradeCategory.position)))
        category = next((c for c in categories if c.name == wanted), categories[0] if categories else None)
        if category is None:
            category = GradeCategory(course_id=course_id, name=wanted, weight=100)
            db.add(category)
            db.flush()
        item = GradeItem(course_id=course_id, category_id=category.id, title=title, source=source, source_id=source_id, max_marks=maximum)
        db.add(item)
    item.title, item.max_marks = title, maximum
    db.flush()
    return item


def set_grade(db: Session, item: GradeItem, student_id: uuid.UUID, marks: Decimal | None, feedback: str = "") -> Grade:
    grade = db.scalars(select(Grade).where(Grade.item_id == item.id, Grade.student_id == student_id)).first() or Grade(item_id=item.id, student_id=student_id)
    grade.marks, grade.feedback = marks, feedback[:600]
    db.add(grade)
    db.flush()
    return grade


def category_percent(scores: list[tuple[Decimal, Decimal, bool]], drop: int) -> Decimal | None:
    """Percentage of a category after dropping the results whose removal helps the student most.

    With different maximum marks that is not always the lowest percentage, so the choices are compared.
    At least one result always counts."""
    if not scores:
        return None
    fixed, movable = [s for s in scores if s[2]], [s for s in scores if not s[2]]
    drop = min(drop, len(movable) - (0 if fixed else 1))

    def ratio(rows: list[tuple[Decimal, Decimal, bool]]) -> Decimal:
        maximum = sum((r[1] for r in rows), Decimal(0))
        return sum((r[0] for r in rows), Decimal(0)) * 100 / maximum if maximum else Decimal(0)

    if drop <= 0:
        return ratio(scores)
    if len(movable) <= 14 and drop <= 3:
        return max(ratio(fixed + list(kept)) for kept in combinations(movable, len(movable) - drop))
    kept = list(movable)
    for _ in range(drop):
        kept = max((kept[:i] + kept[i + 1:] for i in range(len(kept))), key=lambda rows: ratio(fixed + rows))
    return ratio(fixed + kept)


def _load(db: Session, course_id: uuid.UUID) -> tuple[list[GradeCategory], list[GradeItem], dict[uuid.UUID, dict[uuid.UUID, Grade]]]:
    categories = list(db.scalars(select(GradeCategory).where(GradeCategory.course_id == course_id).order_by(GradeCategory.position)))
    items = list(db.scalars(select(GradeItem).where(GradeItem.course_id == course_id).order_by(GradeItem.created_at)))
    grades: dict[uuid.UUID, dict[uuid.UUID, Grade]] = defaultdict(dict)
    for grade in db.scalars(select(Grade).where(Grade.item_id.in_([i.id for i in items]))):
        grades[grade.student_id][grade.item_id] = grade
    return categories, items, grades


def _total(categories: list[GradeCategory], items: list[GradeItem], own: dict[uuid.UUID, Grade]) -> tuple[float | None, dict[str, float | None]]:
    parts: dict[str, float | None] = {}
    points = weights = Decimal(0)
    for category in categories:
        scores = [(own[i.id].marks, i.max_marks, i.never_drop) for i in items if i.category_id == category.id and i.id in own and own[i.id].marks is not None and not own[i.id].is_excused]
        value = category_percent(scores, category.drop_lowest)  # type: ignore[arg-type]
        parts[str(category.id)] = float(value.quantize(Decimal("0.1"), ROUND_HALF_UP)) if value is not None else None
        if value is not None:
            points += value * category.weight
            weights += category.weight
    return (float((points / weights).quantize(Decimal("0.1"), ROUND_HALF_UP)) if weights else None), parts


def totals(db: Session, course: Course, students: Iterable[uuid.UUID]) -> dict[uuid.UUID, float | None]:
    """Only categories that have marks count, so a new term doesn't start everyone at zero."""
    categories, items, grades = _load(db, course.id)
    return {s: _total(categories, items, grades.get(s, {}))[0] for s in students}


def book(db: Session, course: Course, people: list[dict[str, Any]]) -> dict[str, Any]:
    categories, items, grades = _load(db, course.id)
    letter = _letters(db, course)
    rows = []
    for person in people:
        own = grades.get(person["id"], {})
        total, parts = _total(categories, items, own)
        rows.append(person | {"total": total, "letter": letter(total), "categories": parts, "grades": {
            str(i): {"marks": float(g.marks) if g.marks is not None else None, "is_excused": g.is_excused, "feedback": g.feedback} for i, g in own.items()}})
    return {"categories": [{"id": c.id, "name": c.name, "weight": float(c.weight), "drop_lowest": c.drop_lowest} for c in categories],
            "items": [{"id": i.id, "category_id": i.category_id, "title": i.title, "source": i.source, "source_id": i.source_id, "max_marks": float(i.max_marks), "never_drop": i.never_drop} for i in items], "students": rows}


def _letters(db: Session, course: Course) -> Any:
    from app.core.errors import AppError
    from app.modules.academics.rules import grade_for
    from app.modules.academics.service import rules_for_class

    try:
        rules = rules_for_class(db, course.class_id) if course.class_id else None
    except AppError:
        rules = None
    return lambda value: grade_for(rules, Decimal(str(value))) if rules and value is not None else None


def need_item(db: Session, item_id: uuid.UUID) -> GradeItem:
    item = db.get(GradeItem, item_id)
    if item is None:
        raise not_found("Grade column")
    return item
