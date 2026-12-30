import uuid
from datetime import date
from typing import Any

from sqlalchemy import Select, or_, select, true
from sqlalchemy.orm import Session

from app.core.context import Ctx
from app.core.errors import conflict, forbidden, not_found
from app.modules.academics import models as m
from app.modules.academics.rules import Component, Rules
from app.modules.people.models import Enrolment, Student


def current_year(db: Session) -> m.AcademicYear:
    year = db.scalars(select(m.AcademicYear).where(m.AcademicYear.is_current)).first()
    if year is None:
        raise conflict("Set up the academic year first, under Academics.", "no_academic_year")
    return year


def year_or_current(db: Session, year_id: uuid.UUID | None) -> m.AcademicYear:
    if year_id is None:
        return current_year(db)
    year = db.get(m.AcademicYear, year_id)
    if year is None:
        raise not_found("Academic year")
    return year


def assigned_sections(db: Session, employee_id: uuid.UUID | None) -> set[uuid.UUID]:
    """Sections a teacher teaches this year, or is class teacher of."""
    if employee_id is None:
        return set()
    teaching = select(m.TeachingAssignment.section_id).join(m.AcademicYear, m.AcademicYear.id == m.TeachingAssignment.academic_year_id)\
        .where(m.TeachingAssignment.employee_id == employee_id, m.AcademicYear.is_current)
    return set(db.scalars(teaching)) | set(db.scalars(select(m.Section.id).where(m.Section.class_teacher_id == employee_id)))


def visible_sections(db: Session, ctx: Ctx) -> set[uuid.UUID] | None:
    """None means every section. A teacher gets the assigned ones."""
    if ctx.scope == "school":
        return None
    return assigned_sections(db, ctx.employee_id) if ctx.scope == "assigned" else set()


def need_section(db: Session, ctx: Ctx, section_id: uuid.UUID) -> m.Section:
    section = db.get(m.Section, section_id)
    if section is None:
        raise not_found("Section")
    allowed = visible_sections(db, ctx)
    if allowed is not None and section_id not in allowed:
        raise forbidden("You are not assigned to this section.")
    return section


def teaches(db: Session, ctx: Ctx, section_id: uuid.UUID, subject_id: uuid.UUID) -> bool:
    if ctx.scope == "school":
        return True
    return db.scalar(select(m.TeachingAssignment.id).join(m.AcademicYear, m.AcademicYear.id == m.TeachingAssignment.academic_year_id).where(
        m.AcademicYear.is_current, m.TeachingAssignment.section_id == section_id, m.TeachingAssignment.subject_id == subject_id,
        m.TeachingAssignment.employee_id == ctx.employee_id).limit(1)) is not None


def visible_student_filter(db: Session, ctx: Ctx) -> Any:
    """A WHERE condition limiting students to those this member of staff may see."""
    allowed = visible_sections(db, ctx)
    if allowed is None:
        return true()
    return Student.id.in_(select(Enrolment.student_id).where(Enrolment.section_id.in_(allowed), Enrolment.status == "enrolled"))


def need_student(db: Session, ctx: Ctx, student_id: uuid.UUID) -> Student:
    student = db.scalars(select(Student).where(Student.id == student_id, Student.deleted_at.is_(None), visible_student_filter(db, ctx))).first()
    if student is None:
        raise not_found("Student")
    return student


def roster_query(section_id: uuid.UUID, year_id: uuid.UUID) -> Select[Any]:
    return (select(Student.id, Student.full_name, Student.admission_no, Student.photo_file_id, Student.gender, Enrolment.roll_no)
            .join(Enrolment, Enrolment.student_id == Student.id)
            .where(Enrolment.section_id == section_id, Enrolment.academic_year_id == year_id, Enrolment.status == "enrolled",
                   Student.deleted_at.is_(None))
            .order_by(Enrolment.roll_no.nulls_last(), Student.full_name))


def roster(db: Session, section_id: uuid.UUID, year_id: uuid.UUID) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in db.execute(roster_query(section_id, year_id))]


def students_taking(db: Session, section_id: uuid.UUID, year_id: uuid.UUID, subject_id: uuid.UUID) -> list[dict[str, Any]]:
    """The roster, narrowed to those who chose the subject when it is optional."""
    people = roster(db, section_id, year_id)
    link = db.scalars(select(m.ClassSubject).join(m.Section, m.Section.class_id == m.ClassSubject.class_id)
                      .where(m.Section.id == section_id, m.ClassSubject.subject_id == subject_id)).first()
    if link is None or not link.is_optional:
        return people
    chosen = set(db.scalars(select(m.StudentSubject.student_id).where(m.StudentSubject.academic_year_id == year_id,
                                                                      m.StudentSubject.class_subject_id == link.id)))
    return [p for p in people if p["id"] in chosen]


def section_names(db: Session, ids: Any = None) -> dict[uuid.UUID, str]:
    query = select(m.Section.id, m.SchoolClass.name, m.Section.name).join(m.SchoolClass, m.SchoolClass.id == m.Section.class_id)
    if ids is not None:
        query = query.where(m.Section.id.in_(set(ids)))
    return {row[0]: f"{row[1]} {row[2]}" for row in db.execute(query)}


def rules_for_class(db: Session, class_id: uuid.UUID) -> Rules:
    raw = db.scalar(select(m.AcademicPolicy.rules).join(m.SchoolClass, m.SchoolClass.policy_id == m.AcademicPolicy.id)
                    .where(m.SchoolClass.id == class_id))
    if raw is None:
        raise conflict("This class has no assessment rules yet. Choose them under Academics, Board rules.", "no_rules")
    return Rules.model_validate(raw)


def components_for(link: m.ClassSubject | None, rules: Rules) -> list[Component]:
    if link and link.components:
        return [Component.model_validate(c) for c in link.components]
    if link and link.has_practical and rules.practical_components:
        return rules.practical_components
    return rules.components


def apply_board(db: Session, code: str) -> int:
    """Copy a board's rules into the school and point each class at the right group."""
    board = db.scalars(select(m.Board).where(m.Board.code == code)).first()
    if board is None:
        raise not_found("Board")
    existing = {(p.board_code, p.group_key): p for p in db.scalars(select(m.AcademicPolicy))}
    policies: list[tuple[list[int], m.AcademicPolicy]] = []
    for group in board.groups:
        policy = existing.get((code, group["key"]))
        if policy is None:
            short = board.name.split(" (")[0]
            policy = m.AcademicPolicy(name=f"{group['name']}, {short}"[:120], board_code=code, group_key=group["key"], rules=group["rules"])
            db.add(policy)
        elif not policy.is_customised:
            policy.rules = group["rules"]
        policies.append((group["classes"], policy))
    db.flush()
    linked = 0
    for school_class in db.scalars(select(m.SchoolClass)):
        match = next((p for (low, high), p in policies if low <= school_class.level <= high), None)
        if match:
            school_class.policy_id = match.id
            linked += 1
    db.flush()
    return linked


def working_days(db: Session, year: m.AcademicYear, start: date, end: date) -> list[date]:
    """Dates school is open: the weekly pattern, minus holidays, plus declared working days."""
    from datetime import timedelta

    from app.modules.tenancy.models import Tenant

    settings = db.scalar(select(Tenant.settings).where(Tenant.id == db.info["tenant_id"])) or {}
    open_weekdays = set(settings.get("working_weekdays", [0, 1, 2, 3, 4, 5]))
    closed, opened = set(), set()
    for event in db.scalars(select(m.CalendarEvent).where(m.CalendarEvent.academic_year_id == year.id, m.CalendarEvent.class_id.is_(None),
                                                          m.CalendarEvent.kind.in_(("holiday", "vacation", "working_day")),
                                                          m.CalendarEvent.starts_on <= end, m.CalendarEvent.ends_on >= start)):
        days = {event.starts_on + timedelta(days=n) for n in range((event.ends_on - event.starts_on).days + 1)}
        (opened if event.kind == "working_day" else closed).update(days)
    span = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return [d for d in span if d in opened or (d.weekday() in open_weekdays and d not in closed)]


def subject_options(db: Session, class_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(select(m.ClassSubject, m.Subject).join(m.Subject, m.Subject.id == m.ClassSubject.subject_id)
                      .where(m.ClassSubject.class_id == class_id).order_by(m.ClassSubject.position, m.Subject.name))
    return [{"class_subject_id": link.id, "subject_id": s.id, "name": s.name, "code": s.code, "kind": s.kind, "color": s.color,
             "is_optional": link.is_optional, "has_practical": link.has_practical, "periods_per_week": link.periods_per_week} for link, s in rows]


def name_filter(column: Any, text: str) -> Any:
    words = [w for w in text.strip().split() if w][:5]
    return or_(true()) if not words else column.ilike("%" + "%".join(words) + "%")
