"""Guided setup. Progress is read from the school's real records, so a step is done only when the data exists."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from app.core import cache
from app.core.audit import audit
from app.core.context import Db, Member, require
from app.core.db import Session, after_commit
from app.core.errors import conflict, invalid
from app.modules.academics import models as a
from app.modules.academics.service import apply_board
from app.modules.fees.models import ExpenseCategory, FeeHead, FeeStructure
from app.modules.hr.models import LeaveType, SalaryComponent
from app.modules.people.models import Designation, Employee, Student
from app.modules.tenancy.models import Tenant
from app.modules.timetable.models import Period, Timetable

router = APIRouter(prefix="/setup", tags=["Setup"], dependencies=[require("school.write")])

SUBJECTS = {
    "early": [("ENG", "English", "language"), ("HIN", "Hindi", "language"), ("MAT", "Mathematics", "scholastic"), ("EVS", "Environmental studies", "scholastic"), ("ART", "Art", "co_scholastic")],
    "middle": [("ENG", "English", "language"), ("HIN", "Hindi", "language"), ("SAN", "Sanskrit", "language"), ("MAT", "Mathematics", "scholastic"), ("SCI", "Science", "scholastic"), ("SST", "Social science", "scholastic"), ("COM", "Computer studies", "skill"), ("ART", "Art", "co_scholastic"), ("PED", "Physical education", "co_scholastic")],
    "secondary": [("ENG", "English", "language"), ("HIN", "Hindi", "language"), ("MAT", "Mathematics", "scholastic"), ("SCI", "Science", "scholastic"), ("SST", "Social science", "scholastic"), ("COM", "Computer studies", "skill"), ("PED", "Physical education", "co_scholastic")],
    "senior": [("ENG", "English", "language"), ("PHY", "Physics", "scholastic"), ("CHE", "Chemistry", "scholastic"), ("MAT", "Mathematics", "scholastic"), ("BIO", "Biology", "scholastic"), ("CSC", "Computer science", "skill"), ("PED", "Physical education", "co_scholastic")],
}
PRACTICAL = {"PHY", "CHE", "BIO", "CSC"}
OPTIONAL = {("senior", "BIO"), ("senior", "MAT"), ("senior", "CSC")}
PERIODS_PER_WEEK = {"MAT": 7, "SCI": 6, "ENG": 6, "HIN": 5, "SST": 6, "EVS": 5, "PHY": 7, "CHE": 7, "BIO": 6, "CSC": 5, "SAN": 3, "COM": 2, "ART": 2, "PED": 2}
COLORS = {"ENG": "#2F5D8A", "HIN": "#9A4B2A", "SAN": "#8A5A1F", "MAT": "#1F4D3F", "SCI": "#3E6B8C", "SST": "#7A5C2E", "EVS": "#4C7A3F", "COM": "#4A4F7C", "ART": "#A0466B", "PED": "#5B6B62", "PHY": "#355C7D", "CHE": "#6B4C7A", "BIO": "#3F7A5A", "CSC": "#4A4F7C"}
CLASS_NAMES = {-2: "Nursery", -1: "LKG", 0: "UKG"}


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class YearBody(Body):
    name: Annotated[str, Field(min_length=4, max_length=20)]
    starts_on: date
    ends_on: date


class ClassesBody(Body):
    from_level: Annotated[int, Field(ge=-2, le=12)]
    to_level: Annotated[int, Field(ge=-2, le=12)]
    sections: Annotated[list[Annotated[str, Field(min_length=1, max_length=20)]], Field(min_length=1, max_length=12)]
    capacity: Annotated[int, Field(ge=5, le=100)] = 40
    with_subjects: bool = True


def stage(level: int) -> str:
    return "early" if level <= 2 else "middle" if level <= 8 else "secondary" if level <= 10 else "senior"


def _count(db: Session, model: Any, *where: Any) -> int:
    return db.scalar(select(func.count(model.id)).where(*where)) or 0


@router.get("")
def status(db: Db, ctx: Member) -> dict[str, Any]:
    tenant = db.get_one(Tenant, ctx.tenant)
    year = db.scalars(select(a.AcademicYear).where(a.AcademicYear.is_current)).first()
    counts = {"classes": _count(db, a.SchoolClass), "sections": _count(db, a.Section), "subjects": _count(db, a.Subject), "class_subjects": _count(db, a.ClassSubject), "staff": _count(db, Employee, Employee.deleted_at.is_(None)),
              "teachers": _count(db, Employee, Employee.is_teaching, Employee.deleted_at.is_(None)), "students": _count(db, Student, Student.deleted_at.is_(None)), "fee_structures": _count(db, FeeStructure, FeeStructure.status == "active"),
              "periods": _count(db, Period), "timetables": _count(db, Timetable, Timetable.status == "published"), "teaching": _count(db, a.TeachingAssignment)}
    steps = [
        {"key": "profile", "title": "School details", "done": bool(tenant.address and tenant.principal_name), "detail": tenant.name},
        {"key": "board", "title": "Board and rules", "done": _count(db, a.AcademicPolicy) > 0, "detail": tenant.board_code or ""},
        {"key": "year", "title": "Academic year", "done": year is not None, "detail": year.name if year else ""},
        {"key": "classes", "title": "Classes and sections", "done": counts["sections"] > 0, "detail": f"{counts['classes']} classes, {counts['sections']} sections" if counts["sections"] else ""},
        {"key": "subjects", "title": "Subjects", "done": counts["class_subjects"] > 0, "detail": f"{counts['subjects']} subjects" if counts["subjects"] else ""},
        {"key": "staff", "title": "Teachers and staff", "done": counts["teachers"] > 0, "detail": f"{counts['staff']} people" if counts["staff"] else ""},
        {"key": "students", "title": "Students and parents", "done": counts["students"] > 0, "detail": f"{counts['students']} students" if counts["students"] else ""},
        {"key": "fees", "title": "Fees", "done": counts["fee_structures"] > 0, "detail": f"{counts['fee_structures']} active structures" if counts["fee_structures"] else ""},
        {"key": "timetable", "title": "Timetable", "done": counts["timetables"] > 0, "detail": "Published" if counts["timetables"] else (f"{counts['periods']} periods" if counts["periods"] else "")},
        {"key": "branding", "title": "School branding", "done": tenant.logo_file_id is not None, "detail": "", "optional": True},
    ]
    return {"steps": steps, "counts": counts, "completed_at": tenant.onboarding.get("completed_at"), "ready": all(s["done"] for s in steps[:5])}


@router.post("/year", status_code=201)
def create_year(body: YearBody, db: Db, ctx: Member) -> dict[str, Any]:
    if not 200 <= (body.ends_on - body.starts_on).days <= 400:
        raise invalid("An academic year is usually about twelve months long.", ends_on="Check the dates.")
    db.execute(update(a.AcademicYear).where(a.AcademicYear.is_current).values(is_current=False))
    year = a.AcademicYear(name=body.name, starts_on=body.starts_on, ends_on=body.ends_on, is_current=True)
    db.add(year)
    db.flush()
    audit(db, ctx, "setup.year", "academic_years", year.id, summary=f"Set up {year.name}")
    return {"id": year.id, "name": year.name}


def create_classes(db: Session, low: int, high: int, sections: list[str], capacity: int, with_subjects: bool) -> dict[str, int]:
    """Adds missing classes, sections and usual subjects. Existing records are left as they are."""
    classes = {c.level: c for c in db.scalars(select(a.SchoolClass)) if not c.stream}
    subjects = {s.code: s for s in db.scalars(select(a.Subject))}
    made = {"classes": 0, "sections": 0, "subjects": 0}
    for level in range(low, high + 1):
        school_class = classes.get(level)
        if school_class is None:
            school_class = classes[level] = a.SchoolClass(name=CLASS_NAMES.get(level, f"Class {level}"), level=level)
            db.add(school_class)
            db.flush()
            made["classes"] += 1
        existing = {s.name.lower() for s in db.scalars(select(a.Section).where(a.Section.class_id == school_class.id))}
        for position, name in enumerate(dict.fromkeys(sections)):
            if name.lower() not in existing:
                db.add(a.Section(class_id=school_class.id, name=name, capacity=capacity, position=position))
                made["sections"] += 1
        if with_subjects:
            linked = set(db.scalars(select(a.ClassSubject.subject_id).where(a.ClassSubject.class_id == school_class.id)))
            for position, (code, name, kind) in enumerate(SUBJECTS[stage(level)]):
                subject = subjects.get(code)
                if subject is None:
                    subject = subjects[code] = a.Subject(code=code, name=name, kind=kind, color=COLORS[code])
                    db.add(subject)
                    db.flush()
                    made["subjects"] += 1
                if subject.id not in linked:
                    db.add(a.ClassSubject(class_id=school_class.id, subject_id=subject.id, position=position, periods_per_week=PERIODS_PER_WEEK[code], has_practical=stage(level) == "senior" and code in PRACTICAL,
                                          is_optional=(stage(level), code) in OPTIONAL, is_compulsory_pass=code == "ENG" and level >= 9))
    db.flush()
    for level, school_class in classes.items():
        if school_class.next_class_id is None and level + 1 in classes:
            school_class.next_class_id = classes[level + 1].id
    db.flush()
    return made


@router.post("/classes", status_code=201)
def add_classes(body: ClassesBody, db: Db, ctx: Member) -> dict[str, int]:
    if body.to_level < body.from_level:
        raise invalid("The last class comes before the first.", to_level="Must be the same or higher.")
    made = create_classes(db, body.from_level, body.to_level, body.sections, body.capacity, body.with_subjects)
    if code := db.scalar(select(Tenant.board_code).where(Tenant.id == ctx.tenant)):
        apply_board(db, code)
    audit(db, ctx, "setup.classes", "classes", summary=f"Added {made['classes']} classes and {made['sections']} sections")
    return made


DEFAULTS: dict[str, Any] = {
    "leave": [("CL", "Casual leave", 12, True), ("SL", "Sick leave", 10, True), ("EL", "Earned leave", 15, True), ("LWP", "Leave without pay", 0, False)],
    "heads": [("TUI", "Tuition fee", "tuition"), ("ADM", "Admission fee", "admission"), ("EXM", "Examination fee", "examination"), ("LAB", "Laboratory fee", "laboratory"), ("ACT", "Activity fee", "activity"), ("TRN", "Transport", "transport"), ("LATE", "Late fee", "late_fee")],
    "salary": [("BASIC", "Basic pay", "earning", "fixed", True, 1), ("DA", "Dearness allowance", "earning", "percent_of_basic", False, 2), ("HRA", "House rent allowance", "earning", "percent_of_basic", False, 3), ("TA", "Travel allowance", "earning", "fixed", False, 4), ("PF", "Provident fund", "deduction", "percent_of_basic", False, 10), ("PT", "Professional tax", "deduction", "fixed", False, 11)],
    "expenses": ["Electricity and water", "Repairs and maintenance", "Stationery", "Events", "Fuel", "Other"],
    "designations": [("Principal", True), ("Vice principal", True), ("Senior teacher", True), ("Teacher", True), ("Accountant", False), ("Librarian", False), ("Office assistant", False), ("Driver", False)],
}


def add_defaults(db: Session) -> int:
    """Usual leave types, fee heads, salary components, periods and job titles. Only what is missing is added."""
    count = 0

    def add(model: Any, column: Any, value: str, **fields: Any) -> None:
        nonlocal count
        if db.scalar(select(model.id).where(column == value)) is None:
            db.add(model(**fields))
            count += 1

    for code, name, days, paid in DEFAULTS["leave"]:
        add(LeaveType, LeaveType.code, code, code=code, name=name, days_per_year=Decimal(days), is_paid=paid)
    for code, name, category in DEFAULTS["heads"]:
        add(FeeHead, FeeHead.code, code, code=code, name=name, category=category)
    for code, name, kind, method, basic, position in DEFAULTS["salary"]:
        add(SalaryComponent, SalaryComponent.code, code, code=code, name=name, kind=kind, method=method, is_basic=basic, position=position, is_prorated=kind == "earning")
    for name in DEFAULTS["expenses"]:
        add(ExpenseCategory, ExpenseCategory.name, name, name=name)
    for name, teaching in DEFAULTS["designations"]:
        add(Designation, Designation.name, name, name=name, is_teaching=teaching)
    if not _count(db, Period):
        clock = datetime.combine(date.today(), time(8, 0))
        for position, (name, minutes, is_break) in enumerate((("Period 1", 40, False), ("Period 2", 40, False), ("Period 3", 40, False), ("Short break", 15, True), ("Period 4", 40, False), ("Period 5", 40, False), ("Lunch", 30, True), ("Period 6", 40, False), ("Period 7", 40, False)), 1):
            db.add(Period(name=name, position=position, starts_at=clock.time(), ends_at=(clock + timedelta(minutes=minutes)).time(), is_break=is_break))
            clock += timedelta(minutes=minutes)
            count += 1
    db.flush()
    return count


@router.post("/defaults", status_code=201)
def defaults(db: Db, ctx: Member) -> dict[str, int]:
    added = add_defaults(db)
    audit(db, ctx, "setup.defaults", "tenants", ctx.tenant_id, summary=f"Added {added} usual settings")
    return {"added": added}


@router.post("/complete", status_code=204)
def complete(db: Db, ctx: Member) -> None:
    if not status(db, ctx)["ready"]:
        raise conflict("Finish the school details, board, year, classes and subjects first.")
    tenant = db.get_one(Tenant, ctx.tenant)
    tenant.onboarding = {**tenant.onboarding, "completed_at": datetime.now(UTC).isoformat()}
    audit(db, ctx, "setup.complete", "tenants", tenant.id, summary="Finished setting up the school")
    after_commit(db, lambda: cache.bump_tenant(ctx.tenant))


class Teaching(Body):
    section_id: uuid.UUID
    rows: Annotated[dict[uuid.UUID, uuid.UUID | None], Field(max_length=40)]
    class_teacher_id: uuid.UUID | None = None


@router.put("/teaching", status_code=204)
def set_teaching(body: Teaching, db: Db, ctx: Member) -> None:
    """Who teaches each subject in a section, saved together."""
    from sqlalchemy import delete

    from app.modules.academics.service import current_year

    year, section = current_year(db), db.get(a.Section, body.section_id)
    if section is None:
        raise invalid("Choose a section.", section_id="Not found.")
    subjects = set(db.scalars(select(a.ClassSubject.subject_id).where(a.ClassSubject.class_id == section.class_id)))
    teachers = set(db.scalars(select(Employee.id).where(Employee.is_teaching, Employee.status == "active", Employee.deleted_at.is_(None))))
    chosen = {t for t in body.rows.values() if t} | ({body.class_teacher_id} if body.class_teacher_id else set())
    if set(body.rows) - subjects or chosen - teachers:
        raise invalid("Choose subjects of this class and active teachers.", rows="Not valid.")
    db.execute(delete(a.TeachingAssignment).where(a.TeachingAssignment.academic_year_id == year.id, a.TeachingAssignment.section_id == section.id, a.TeachingAssignment.subject_id.in_(body.rows)))
    db.add_all(a.TeachingAssignment(academic_year_id=year.id, section_id=section.id, subject_id=s, employee_id=t) for s, t in body.rows.items() if t)
    if "class_teacher_id" in body.model_fields_set:
        section.class_teacher_id = body.class_teacher_id
    db.flush()
    audit(db, ctx, "academics.teaching", "sections", section.id, summary="Changed who teaches this section")
