import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select, update

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict, with_labels
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics import models as m
from app.modules.academics import service
from app.modules.academics.rules import Rules
from app.modules.people.models import Employee, Enrolment

router = APIRouter()
TAG = ["Academics"]

describe(m.AcademicYear, lambda t: t.name, ("name",))
describe(m.AcademicPolicy, lambda t: t.name, ("name",))
describe(m.SchoolClass, lambda t: t.name, ("name",))
describe(m.Subject, lambda t: t.name, ("name", "code"))
describe(m.Room, lambda t: t.name, ("name",))
describe(m.SyllabusUnit, lambda t: t.title, ("title",))
describe(m.Section, lambda t: select(m.SchoolClass.name + " " + t.name).where(m.SchoolClass.id == t.class_id).scalar_subquery(), ("name",))
describe(m.ClassSubject, lambda t: select(m.SchoolClass.name + ", " + m.Subject.name).where(
    m.SchoolClass.id == t.class_id, m.Subject.id == t.subject_id).correlate(t).scalar_subquery(), ())


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# Boards and rules ------------------------------------------------------------------------------------------

@router.get("/boards", tags=TAG)
def boards(db: Db, ctx: Member) -> list[dict[str, Any]]:
    return [row_dict(b) for b in db.scalars(select(m.Board).order_by(m.Board.position))]


class ApplyBoard(Body):
    board_code: Annotated[str, Field(max_length=40)]


@router.post("/academics/apply-board", tags=TAG, dependencies=[require("academics.write")])
def apply_board(body: ApplyBoard, db: Db, ctx: Member) -> dict[str, int]:
    from app.modules.tenancy.models import Tenant

    linked = service.apply_board(db, body.board_code)
    db.get_one(Tenant, ctx.tenant).board_code = body.board_code
    audit(db, ctx, "academics.apply_board", "academic_policies", summary=f"Applied {body.board_code} rules to {linked} classes")
    return {"classes": linked}


@router.get("/academics/policies", tags=TAG, dependencies=[require("academics.read")])
def policies(db: Db) -> list[dict[str, Any]]:
    used: dict[uuid.UUID, list[str]] = {}
    for policy_id, name in db.execute(select(m.SchoolClass.policy_id, m.SchoolClass.name).order_by(m.SchoolClass.level)):
        used.setdefault(policy_id, []).append(name)
    groups = {(b.code, g["key"]): {"evidence": g["evidence"], "source": g["source"], "url": b.source_url}
              for b in db.scalars(select(m.Board)) for g in b.groups}
    return [row_dict(p) | {"classes": used.get(p.id, []), "origin": groups.get((p.board_code, p.group_key))}
            for p in db.scalars(select(m.AcademicPolicy).order_by(m.AcademicPolicy.created_at))]


class PolicyBody(Body):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    rules: dict[str, Any]


@router.put("/academics/policies/{policy_id}", tags=TAG, dependencies=[require("academics.write")])
def update_policy(policy_id: uuid.UUID, body: PolicyBody, db: Db, ctx: Member) -> dict[str, Any]:
    policy = db.scalars(select(m.AcademicPolicy).where(m.AcademicPolicy.id == policy_id).with_for_update()).first()
    if policy is None:
        raise not_found("Rules")
    try:
        rules = Rules.model_validate(body.rules).model_dump(mode="json")
    except ValidationError as exc:
        first = exc.errors()[0]
        raise invalid(first["msg"].removeprefix("Value error, "), **{".".join(str(p) for p in first["loc"]) or "rules": first["msg"]}) from exc
    audit(db, ctx, "academics.rules", "academic_policies", policy.id, summary=f"Changed the rules for {body.name}",
          changes={"rules": [policy.rules, rules]})
    policy.name, policy.rules, policy.is_customised = body.name, rules, True
    db.flush()
    return row_dict(policy)


# Classes, sections and teaching ----------------------------------------------------------------------------

@router.get("/academics/structure", tags=TAG, dependencies=[require("academics.read", "students.read")])
def structure(db: Db, ctx: Member) -> list[dict[str, Any]]:
    """Classes with their sections, for every class picker in the app. Teachers get their own sections."""
    allowed = service.visible_sections(db, ctx)
    year = db.scalars(select(m.AcademicYear).where(m.AcademicYear.is_current)).first()
    counts: dict[uuid.UUID, int] = {}
    if year:
        counts = dict(db.execute(select(Enrolment.section_id, func.count(Enrolment.id)).where(
            Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled").group_by(Enrolment.section_id)).tuples().all())
    teachers = {e.id: e.full_name for e in db.execute(select(Employee.id, Employee.full_name).where(
        Employee.id.in_(select(m.Section.class_teacher_id))))}
    sections: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for s in db.scalars(select(m.Section).order_by(m.Section.position, m.Section.name)):
        if allowed is None or s.id in allowed:
            sections.setdefault(s.class_id, []).append({
                "id": s.id, "name": s.name, "capacity": s.capacity, "students": counts.get(s.id, 0), "room_id": s.room_id,
                "class_teacher_id": s.class_teacher_id, "class_teacher": teachers.get(s.class_teacher_id) if s.class_teacher_id else None})
    return [{"id": c.id, "name": c.name, "level": c.level, "stream": c.stream, "policy_id": c.policy_id, "sections": sections.get(c.id, [])}
            for c in db.scalars(select(m.SchoolClass).order_by(m.SchoolClass.level, m.SchoolClass.name)) if allowed is None or c.id in sections]


@router.get("/academics/classes/{class_id}/subjects", tags=TAG, dependencies=[require("academics.read", "students.read")])
def class_subjects(class_id: uuid.UUID, db: Db) -> list[dict[str, Any]]:
    return service.subject_options(db, class_id)


@router.get("/academics/my-teaching", tags=TAG)
def my_teaching(db: Db, ctx: Member) -> list[dict[str, Any]]:
    """Section and subject pairs for the signed-in teacher."""
    if ctx.employee_id is None:
        return []
    year = service.current_year(db)
    names = service.section_names(db)
    rows = db.execute(select(m.TeachingAssignment, m.Subject, m.Section).join(m.Subject, m.Subject.id == m.TeachingAssignment.subject_id)
                      .join(m.Section, m.Section.id == m.TeachingAssignment.section_id)
                      .where(m.TeachingAssignment.academic_year_id == year.id, m.TeachingAssignment.employee_id == ctx.employee_id))
    return sorted(({"section_id": s.id, "class_id": s.class_id, "section": names[s.id], "subject_id": sub.id, "subject": sub.name,
                    "color": sub.color, "is_class_teacher": s.class_teacher_id == ctx.employee_id} for _, sub, s in rows),
                  key=lambda r: (r["section"], r["subject"]))


@router.get("/academics/sections/{section_id}/roster", tags=TAG, dependencies=[require("students.read")])
def roster(section_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    service.need_section(db, ctx, section_id)
    return service.roster(db, section_id, service.current_year(db).id)


@router.post("/academics/years/{year_id}/make-current", tags=TAG, status_code=204, dependencies=[require("academics.write")])
def make_current(year_id: uuid.UUID, db: Db, ctx: Member) -> None:
    year = db.get(m.AcademicYear, year_id)
    if year is None:
        raise not_found("Academic year")
    db.execute(update(m.AcademicYear).where(m.AcademicYear.is_current).values(is_current=False))
    db.execute(update(m.AcademicYear).where(m.AcademicYear.id == year_id).values(is_current=True))
    audit(db, ctx, "academics.year", "academic_years", year.id, summary=f"{year.name} is now the current year")


@router.get("/academics/optional-subjects", tags=TAG, dependencies=[require("students.read")])
def optional_subjects(section_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    """The section's students, each with the optional subjects they chose."""
    service.need_section(db, ctx, section_id)
    year = service.current_year(db)
    people = service.roster(db, section_id, year.id)
    chosen: dict[uuid.UUID, list[uuid.UUID]] = {}
    for student_id, link_id in db.execute(select(m.StudentSubject.student_id, m.StudentSubject.class_subject_id).where(
            m.StudentSubject.academic_year_id == year.id, m.StudentSubject.student_id.in_([p["id"] for p in people]))):
        chosen.setdefault(student_id, []).append(link_id)
    return [p | {"optional": chosen.get(p["id"], [])} for p in people]


class OptionalSubjects(Body):
    student_id: uuid.UUID
    class_subject_ids: list[uuid.UUID]


@router.put("/academics/optional-subjects", tags=TAG, status_code=204, dependencies=[require("students.write")])
def set_optional_subjects(body: OptionalSubjects, db: Db, ctx: Member) -> None:
    from sqlalchemy import delete

    year = service.current_year(db)
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == body.student_id, Enrolment.academic_year_id == year.id)).first()
    if enrolment is None:
        raise not_found("Enrolment")
    valid = set(db.scalars(select(m.ClassSubject.id).where(m.ClassSubject.class_id == enrolment.class_id, m.ClassSubject.is_optional)))
    if not set(body.class_subject_ids) <= valid:
        raise invalid("Choose optional subjects of the student's own class.", class_subject_ids="Not offered in this class.")
    db.execute(delete(m.StudentSubject).where(m.StudentSubject.student_id == body.student_id, m.StudentSubject.academic_year_id == year.id))
    db.add_all(m.StudentSubject(academic_year_id=year.id, student_id=body.student_id, class_subject_id=i) for i in set(body.class_subject_ids))
    audit(db, ctx, "students.subjects", "students", body.student_id, summary="Changed optional subjects")


# Syllabus and lesson plans ---------------------------------------------------------------------------------

@router.get("/academics/syllabus", tags=TAG, dependencies=[require("academics.read")])
def syllabus(section_id: uuid.UUID, subject_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    section, year = service.need_section(db, ctx, section_id), service.current_year(db)
    link = db.scalars(select(m.ClassSubject).where(m.ClassSubject.class_id == section.class_id, m.ClassSubject.subject_id == subject_id)).first()
    if link is None:
        raise not_found("Subject in this class")
    progress = {p.unit_id: p for p in db.scalars(select(m.SyllabusProgress).where(
        m.SyllabusProgress.academic_year_id == year.id, m.SyllabusProgress.section_id == section_id))}
    units = [row_dict(u) | {"status": progress[u.id].status if u.id in progress else "not_started",
                            "completed_on": progress[u.id].completed_on if u.id in progress else None}
             for u in db.scalars(select(m.SyllabusUnit).where(m.SyllabusUnit.class_subject_id == link.id).order_by(m.SyllabusUnit.position))]
    planned = sum(u["planned_periods"] for u in units)
    covered = sum(u["planned_periods"] for u in units if u["status"] == "completed")
    return {"class_subject_id": link.id, "units": units, "percent": round(covered * 100 / planned) if planned else 0}


class ProgressBody(Body):
    section_id: uuid.UUID
    status: Literal["not_started", "in_progress", "completed"]
    completed_on: date | None = None


@router.put("/academics/syllabus/{unit_id}/progress", tags=TAG, status_code=204, dependencies=[require("academics.plan", "academics.write")])
def set_progress(unit_id: uuid.UUID, body: ProgressBody, db: Db, ctx: Member) -> None:
    section, year = service.need_section(db, ctx, body.section_id), service.current_year(db)
    row = db.execute(select(m.SyllabusUnit, m.ClassSubject).join(m.ClassSubject, m.ClassSubject.id == m.SyllabusUnit.class_subject_id)
                     .where(m.SyllabusUnit.id == unit_id, m.ClassSubject.class_id == section.class_id)).first()
    if row is None:
        raise not_found("Unit")
    if not service.teaches(db, ctx, section.id, row[1].subject_id):
        raise forbidden("Only the subject teacher can update this.")
    progress = db.scalars(select(m.SyllabusProgress).where(m.SyllabusProgress.academic_year_id == year.id, m.SyllabusProgress.unit_id == unit_id,
                                                           m.SyllabusProgress.section_id == section.id)).first()
    progress = progress or m.SyllabusProgress(academic_year_id=year.id, unit_id=unit_id, section_id=section.id)
    progress.status, progress.updated_by = body.status, ctx.employee_id
    progress.completed_on = (body.completed_on or date.today()) if body.status == "completed" else None
    db.add(progress)


class PlanReview(Body):
    decision: Literal["approved", "returned"]
    note: Annotated[str, Field(max_length=400)] = ""


@router.post("/academics/lesson-plans/{plan_id}/review", tags=TAG, dependencies=[require("academics.write")])
def review_plan(plan_id: uuid.UUID, body: PlanReview, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.communication.service import notify

    plan = db.scalars(select(m.LessonPlan).where(m.LessonPlan.id == plan_id).with_for_update()).first()
    if plan is None or plan.status != "submitted":
        raise conflict("Only a submitted plan can be reviewed.")
    if body.decision == "returned" and not body.note:
        raise invalid("Say what should change.", note="This is required.")
    plan.status, plan.review_note, plan.reviewed_at = body.decision, body.note, datetime.now(UTC)
    teacher = db.get_one(Employee, plan.employee_id)
    notify(db, [teacher.user_id], "general", f"Lesson plan {body.decision}: {plan.title}", body.note, "/app/lesson-plans")
    audit(db, ctx, "lesson_plan.review", "lesson_plans", plan.id, summary=f"{body.decision.capitalize()} {plan.title}")
    db.flush()
    return with_labels(db, m.LessonPlan, [row_dict(plan)])[0]


# Registers -------------------------------------------------------------------------------------------------

def _year_dates(db: Session, ctx: Ctx, obj: Any, values: dict[str, Any]) -> None:
    if obj.ends_on <= obj.starts_on:
        raise invalid("The year must end after it starts.", ends_on="Must be later.")


def _event_dates(db: Session, ctx: Ctx, obj: Any, values: dict[str, Any]) -> None:
    if obj.ends_on < obj.starts_on:
        raise invalid("The event must end on or after its first day.", ends_on="Must not be earlier.")


def _own_plans(db: Session, ctx: Ctx, query: Any) -> Any:
    return query if ctx.can("academics.write") else query.where(m.LessonPlan.employee_id == ctx.employee_id)


def _plan_rules(db: Session, ctx: Ctx, obj: Any, values: dict[str, Any]) -> None:
    if not ctx.can("academics.write"):
        if obj.employee_id != ctx.employee_id:
            raise forbidden("You can only write your own lesson plans.")
        if not service.teaches(db, ctx, obj.section_id, obj.subject_id):
            raise forbidden("You don't teach this subject in this section.")
        if values.get("status") in ("approved", "returned"):
            raise forbidden("A coordinator reviews lesson plans.")


R, W = "academics.read", "academics.write"
register(router, Resource("academic_years", m.AcademicYear, "Academic year", "/academics/years", R, W, order="-starts_on",
                          columns=("name", "starts_on", "ends_on", "is_current"), readonly=("is_current",), before_save=_year_dates))
register(router, Resource("classes", m.SchoolClass, "Class", "/academics/classes", R, W, plural="Classes", search=("name",), order="level",
                          columns=("name", "level", "stream", "policy_id", "next_class_id")))
register(router, Resource("sections", m.Section, "Section", "/academics/sections", R, W, search=("name",), order="position,name",
                          columns=("class_id", "name", "class_teacher_id", "room_id", "capacity")))
register(router, Resource("subjects", m.Subject, "Subject", "/academics/subjects", R, W, search=("name", "code"), order="name",
                          filters=("kind",), columns=("code", "name", "kind")))
register(router, Resource("class_subjects", m.ClassSubject, "Class subject", "/academics/class-subjects", R, W, order="position",
                          columns=("class_id", "subject_id", "periods_per_week", "has_practical", "is_optional", "is_compulsory_pass")))
register(router, Resource("rooms", m.Room, "Room", "/academics/rooms", R, W, search=("name",), order="name", filters=("kind",),
                          columns=("name", "kind", "capacity", "campus_id")))
register(router, Resource("teaching", m.TeachingAssignment, "Teaching assignment", "/academics/teaching", R, W,
                          columns=("section_id", "subject_id", "employee_id")))
register(router, Resource("calendar", m.CalendarEvent, "Calendar entry", "/academics/calendar", R, W, plural="Calendar entries",
                          search=("title",), order="starts_on", filters=("kind",), before_save=_event_dates,
                          columns=("title", "kind", "starts_on", "ends_on", "class_id")))
register(router, Resource("syllabus_units", m.SyllabusUnit, "Syllabus unit", "/academics/syllabus-units", R, W, search=("title",),
                          order="position", columns=("class_subject_id", "position", "title", "term", "planned_periods", "weight")))
register(router, Resource("lesson_plans", m.LessonPlan, "Lesson plan", "/academics/lesson-plans", R, "academics.plan", search=("title",),
                          order="-week_start", filters=("status",), readonly=("reviewed_at", "review_note"), scope=_own_plans,
                          before_save=_plan_rules, actions=frozenset({"create", "update", "delete"}),
                          columns=("title", "section_id", "subject_id", "week_start", "employee_id", "status")))
