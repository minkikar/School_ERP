import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationError
from sqlalchemy import delete, func, or_, select, update

from app.core import cache
from app.core.audit import audit, changes_of
from app.core.context import Ctx, Db, Member, require
from app.core.crud import PHONE, Resource, _strip_sensitive, describe, hidden_for, page_body, read_upload, register, row_dict
from app.core.db import Session, after_commit
from app.core.errors import AppError, conflict, invalid, not_found
from app.core.export import table_response
from app.core.sequence import next_number
from app.modules.academics.models import AcademicYear, SchoolClass, Section
from app.modules.academics.service import current_year, need_section, need_student, section_names, visible_sections, visible_student_filter
from app.modules.people import service
from app.modules.people.models import (
    BLOOD_GROUPS,
    Department,
    Designation,
    Employee,
    EmploymentEvent,
    Enrolment,
    Guardian,
    Student,
    StudentGuardian,
)

router = APIRouter()
describe(Student, lambda t: t.full_name, ("full_name", "admission_no"), "students.read")
describe(Guardian, lambda t: t.full_name, ("full_name", "phone"), "students.read")
describe(Employee, lambda t: t.full_name, ("full_name", "employee_no"))
describe(Department, lambda t: t.name, ("name",))
describe(Designation, lambda t: t.name, ("name",))

Name = Annotated[str, Field(min_length=2, max_length=160)]
Phone = Annotated[str, Field(pattern=PHONE)]
Relation = Literal["mother", "father", "grandparent", "sibling", "guardian"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GuardianBody(Body):
    guardian_id: uuid.UUID | None = None
    full_name: Name
    phone: Phone
    email: EmailStr | None = None
    relation: Relation = "guardian"
    occupation: Annotated[str, Field(max_length=80)] = ""
    is_primary: bool = False


class StudentFields(Body):
    email: EmailStr | None = None
    phone: Phone | None = None
    blood_group: Literal[BLOOD_GROUPS] | None = None  # type: ignore[valid-type]
    address: Annotated[str, Field(max_length=300)] | None = None
    city: Annotated[str, Field(max_length=80)] | None = None
    state: Annotated[str, Field(max_length=80)] | None = None
    pincode: Annotated[str, Field(pattern=r"^(\d{6})?$")] | None = None
    nationality: Annotated[str, Field(max_length=60)] | None = None
    mother_tongue: Annotated[str, Field(max_length=60)] | None = None
    previous_school: Annotated[str, Field(max_length=200)] | None = None
    previous_class: Annotated[str, Field(max_length=40)] | None = None
    house: Annotated[str, Field(max_length=40)] | None = None
    pen: Annotated[str, Field(pattern=r"^(\d{11})?$")] | None = None
    apaar_id: Annotated[str, Field(pattern=r"^(\d{12})?$")] | None = None
    is_rte: bool | None = None
    social_category: Literal["general", "sc", "st", "obc", "ews"] | None = None
    disability: Annotated[str, Field(max_length=120)] | None = None
    medical_notes: Annotated[str, Field(max_length=4000)] | None = None


class StudentCreate(StudentFields):
    admission_no: Annotated[str, Field(max_length=30)] | None = None
    full_name: Name
    gender: Literal["female", "male", "other"]
    date_of_birth: date
    admitted_on: date | None = None
    section_id: uuid.UUID | None = None
    roll_no: Annotated[int, Field(ge=1, le=999)] | None = None
    guardians: Annotated[list[GuardianBody], Field(min_length=1, max_length=4)]


class StudentUpdate(StudentFields):
    full_name: Name | None = None
    gender: Literal["female", "male", "other"] | None = None
    date_of_birth: date | None = None
    photo_file_id: uuid.UUID | None = None


def _student_rows(db: Session, ctx: Ctx, query: Any) -> list[dict[str, Any]]:
    rows = [dict(r._mapping) for r in db.execute(query)]
    ids = [r["id"] for r in rows]
    names = section_names(db, [r["section_id"] for r in rows if r["section_id"]])
    primary = {r.student_id: r for r in db.execute(
        select(StudentGuardian.student_id, Guardian.full_name, Guardian.phone).join(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(StudentGuardian.student_id.in_(ids)).order_by(StudentGuardian.is_primary))}
    for row in rows:
        contact = primary.get(row["id"])
        row |= {"section": names.get(row["section_id"]), "guardian": contact.full_name if contact else None, "guardian_phone": contact.phone if contact else None}
    return rows


def _student_query(db: Session, ctx: Ctx, q: str, class_id: uuid.UUID | None, section_id: uuid.UUID | None, status: str) -> Any:
    year = db.scalars(select(AcademicYear).where(AcademicYear.is_current)).first()
    query = (select(Student.id, Student.full_name, Student.admission_no, Student.gender, Student.date_of_birth, Student.status, Student.photo_file_id,
                    Student.house, Student.user_id, Enrolment.section_id, Enrolment.class_id, Enrolment.roll_no)
             .outerjoin(Enrolment, (Enrolment.student_id == Student.id) & (Enrolment.academic_year_id == (year.id if year else None)))
             .where(Student.deleted_at.is_(None), visible_student_filter(db, ctx)))
    if status != "all":
        query = query.where(Student.status == status)
    if class_id:
        query = query.where(Enrolment.class_id == class_id)
    if section_id:
        query = query.where(Enrolment.section_id == section_id)
    if q.strip():
        needle = f"%{q.strip()}%"
        contacts = select(StudentGuardian.student_id).join(Guardian, Guardian.id == StudentGuardian.guardian_id).where(or_(
            Guardian.full_name.ilike(needle), Guardian.phone.ilike(needle)))
        query = query.where(or_(Student.full_name.ilike(needle), Student.admission_no.ilike(needle), Student.id.in_(contacts)))
    return query


Status = Literal["active", "transferred", "withdrawn", "alumni", "all"]


@router.get("/students", tags=["Students"], dependencies=[require("students.read")])
def students(db: Db, ctx: Member, q: str = "", class_id: uuid.UUID | None = None, section_id: uuid.UUID | None = None, status: Status = "active",
             sort: Literal["name", "roll", "newest"] = "name", page: Annotated[int, Query(ge=1)] = 1,
             page_size: Annotated[int, Query(ge=1, le=200)] = 25) -> dict[str, Any]:
    query = _student_query(db, ctx, q, class_id, section_id, status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {"name": (Student.full_name,), "roll": (Enrolment.section_id, Enrolment.roll_no), "newest": (Student.admitted_on.desc(), Student.admission_no.desc())}[sort]
    return page_body(_student_rows(db, ctx, query.order_by(*order, Student.id).limit(page_size).offset((page - 1) * page_size)), total, page, page_size)


@router.get("/students/export", tags=["Students"], dependencies=[require("reports.export", "students.write")])
def export_students(db: Db, ctx: Member, q: str = "", class_id: uuid.UUID | None = None, section_id: uuid.UUID | None = None,
                    status: Status = "active", format: Literal["xlsx", "csv"] = "xlsx") -> Response:
    rows = _student_rows(db, ctx, _student_query(db, ctx, q, class_id, section_id, status).order_by(Student.full_name).limit(20_000))
    audit(db, ctx, "students.export", "students", summary=f"Exported {len(rows)} students")
    return table_response("Students", ["Admission number", "Name", "Class", "Roll number", "Gender", "Date of birth", "Guardian", "Guardian phone", "Status"],
                          [[r["admission_no"], r["full_name"], r["section"], r["roll_no"], r["gender"], r["date_of_birth"], r["guardian"],
                            r["guardian_phone"], r["status"]] for r in rows], format)


@router.post("/students", tags=["Students"], status_code=201, dependencies=[require("students.write")])
def create_student(body: StudentCreate, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.people.models import Student as Model

    resource = Resource("students", Model, "Student", "/students", "students.read", "students.write")
    student = service.admit(db, ctx, _strip_sensitive(ctx, resource, body.model_dump()))
    return row_dict(student, hidden_for(ctx, resource))


IMPORT_COLUMNS = {
    "admission number": "admission_no", "name": "full_name", "gender": "gender", "date of birth": "date_of_birth", "class": "class", "section": "section",
    "roll number": "roll_no", "admitted on": "admitted_on", "guardian name": "guardian_name", "guardian phone": "guardian_phone",
    "guardian email": "guardian_email", "relation": "relation", "address": "address", "city": "city", "pincode": "pincode", "blood group": "blood_group",
    "pen": "pen", "previous school": "previous_school",
}


@router.get("/students/import/template", tags=["Students"], dependencies=[require("students.write")])
def import_template() -> Response:
    return table_response("Student import template", [h.capitalize() for h in IMPORT_COLUMNS],
                          [["", "Example Student", "female", "2016-05-14", "Class 5", "A", "", "2026-04-01", "Example Parent", "+91 50000 00000",
                            "parent@example.com", "mother", "12 Example Road", "Pune", "411001", "B+", "", ""]], "xlsx")


def _birth(raw: str) -> str:
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(raw, pattern).date().isoformat()
        except ValueError:
            continue
    return raw


@router.post("/students/import", tags=["Students"], dependencies=[require("students.write")])
def import_students(db: Db, ctx: Member, file: Annotated[UploadFile, File()], commit: bool = False) -> dict[str, Any]:
    """Checks every row first. With commit=true and no errors, all rows are saved together or not at all."""
    from app.modules.platform.service import enforce_limit

    rows = read_upload(file)
    sections = {(c.lower(), s.lower()): i for i, c, s in db.execute(
        select(Section.id, SchoolClass.name, Section.name).join(SchoolClass, SchoolClass.id == Section.class_id)).tuples()}
    taken = {n.lower() for n in db.scalars(select(Student.admission_no))}
    errors, valid, preview, seen = [], [], [], set()
    for number, raw in enumerate(rows, 2):
        row = {IMPORT_COLUMNS[h.lower()]: v for h, v in raw.items() if h.lower() in IMPORT_COLUMNS and v}
        problems: dict[str, str] = {}
        section_id = None
        if row.get("class") or row.get("section"):
            section_id = sections.get((row.pop("class", "").lower(), row.pop("section", "").lower()))
            if section_id is None:
                problems["Class"] = "No such class and section"
        if (admission := row.get("admission_no", "").lower()) and (admission in taken or admission in seen):
            problems["Admission number"] = "Already in use"
        seen.add(admission)
        for name in ("date_of_birth", "admitted_on"):
            if name in row:
                row[name] = _birth(row[name])
        row["gender"] = {"f": "female", "m": "male", "girl": "female", "boy": "male"}.get(row.get("gender", "").lower(), row.get("gender", "").lower())
        guardian = {"full_name": row.pop("guardian_name", ""), "phone": row.pop("guardian_phone", ""), "email": row.pop("guardian_email", None),
                    "relation": row.pop("relation", "guardian").lower()}
        try:
            parsed = StudentCreate(**row, section_id=section_id, guardians=[guardian])  # type: ignore[arg-type]
            service.check_birth_date(parsed.date_of_birth, parsed.admitted_on)
        except ValidationError as exc:
            labels = {v: k.capitalize() for k, v in IMPORT_COLUMNS.items()} | {"phone": "Guardian phone", "email": "Guardian email"}
            for item in exc.errors():
                field = str(item["loc"][-1])
                name = "Guardian name" if item["loc"][0] == "guardians" and field == "full_name" else labels.get(field, field)
                problems.setdefault(name, {"missing": "This is required"}.get(item["type"], item["msg"]))
        except AppError as exc:
            problems |= {"Date of birth": exc.fields.get("date_of_birth", exc.message)}
        if problems:
            errors.append({"row": number, "problems": problems})
        else:
            valid.append((number, parsed))
            if len(preview) < 10:
                preview.append({"row": number, "values": raw})
    created = 0
    if commit and not errors:
        enforce_limit(db, "students", len(valid))
        for number, parsed in valid:
            try:
                with db.begin_nested():
                    service.admit(db, ctx, parsed.model_dump())
                created += 1
            except AppError as exc:
                raise invalid(f"Row {number}: {exc.message} Nothing was imported.") from exc
        audit(db, ctx, "students.import", "students", summary=f"Imported {created} students")
    unknown = [h for h in rows[0] if h.lower() not in IMPORT_COLUMNS]
    return {"rows": len(rows), "valid": len(valid), "created": created, "errors": errors[:200], "error_count": len(errors), "preview": preview,
            "ignored_columns": unknown}


@router.get("/students/{student_id}", tags=["Students"], dependencies=[require("students.read")])
def student_profile(student_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    """Everything this person may see about one student, on one page."""
    from app.modules.portal.service import overview

    student = need_student(db, ctx, student_id)
    resource = Resource("students", Student, "Student", "/students", "students.read", "students.write")
    guardians = [row_dict(g) | {"link_id": link.id, "relation": link.relation, "is_primary": link.is_primary, "can_pick_up": link.can_pick_up,
                                "is_emergency_contact": link.is_emergency_contact}
                 for link, g in db.execute(select(StudentGuardian, Guardian).join(Guardian, Guardian.id == StudentGuardian.guardian_id)
                                           .where(StudentGuardian.student_id == student_id).order_by(StudentGuardian.is_primary.desc()))]
    names, years = section_names(db), {y.id: y.name for y in db.scalars(select(AcademicYear))}
    history = [row_dict(e) | {"section": names.get(e.section_id), "year": years.get(e.academic_year_id)} for e in db.scalars(
        select(Enrolment).where(Enrolment.student_id == student_id).order_by(Enrolment.started_on.desc()))]
    return {"student": row_dict(student, hidden_for(ctx, resource)), "guardians": guardians, "enrolments": history, **overview(db, ctx, student)}


@router.patch("/students/{student_id}", tags=["Students"], dependencies=[require("students.write")])
def update_student(student_id: uuid.UUID, body: StudentUpdate, db: Db, ctx: Member) -> dict[str, Any]:
    resource = Resource("students", Student, "Student", "/students", "students.read", "students.write")
    values = _strip_sensitive(ctx, resource, body.model_dump(exclude_unset=True))
    student = need_student(db, ctx, student_id)
    if values.get("date_of_birth"):
        service.check_birth_date(values["date_of_birth"], student.admitted_on)
    for name, value in values.items():
        column = Student.__table__.columns[name]
        setattr(student, name, value if value is not None or column.nullable else ("" if column.type.python_type is str else getattr(student, name)))
    changed = changes_of(student)
    db.flush()
    if changed:
        audit(db, ctx, "students.update", "students", student.id, summary=f"Changed {student.full_name}'s record", changes=changed)
    return row_dict(student, hidden_for(ctx, resource))


@router.post("/students/{student_id}/guardians", tags=["Students"], status_code=201, dependencies=[require("students.write")])
def add_guardian(student_id: uuid.UUID, body: GuardianBody, db: Db, ctx: Member) -> dict[str, Any]:
    student = need_student(db, ctx, student_id)
    if body.is_primary:
        db.execute(update(StudentGuardian).where(StudentGuardian.student_id == student_id).values(is_primary=False))
    guardian = service.add_guardian(db, student_id, body.model_dump(), body.is_primary)
    audit(db, ctx, "students.guardian_add", "students", student_id, summary=f"Added {guardian.full_name} as {body.relation} of {student.full_name}")
    return row_dict(guardian)


class GuardianLink(Body):
    relation: Relation
    is_primary: bool
    can_pick_up: bool
    is_emergency_contact: bool


@router.patch("/students/{student_id}/guardians/{link_id}", tags=["Students"], status_code=204, dependencies=[require("students.write")])
def update_guardian_link(student_id: uuid.UUID, link_id: uuid.UUID, body: GuardianLink, db: Db, ctx: Member) -> None:
    need_student(db, ctx, student_id)
    link = db.scalars(select(StudentGuardian).where(StudentGuardian.id == link_id, StudentGuardian.student_id == student_id)).first()
    if link is None:
        raise not_found("Guardian")
    if body.is_primary and not link.is_primary:
        db.execute(update(StudentGuardian).where(StudentGuardian.student_id == student_id).values(is_primary=False))
    for name, value in body.model_dump().items():
        setattr(link, name, value)
    audit(db, ctx, "students.guardian_update", "students", student_id, summary="Changed guardian permissions", changes=changes_of(link))


@router.delete("/students/{student_id}/guardians/{link_id}", tags=["Students"], status_code=204, dependencies=[require("students.write")])
def remove_guardian(student_id: uuid.UUID, link_id: uuid.UUID, db: Db, ctx: Member) -> None:
    """Unlinks the guardian, which also ends their access to this child at once."""
    need_student(db, ctx, student_id)
    links = db.scalars(select(StudentGuardian).where(StudentGuardian.student_id == student_id)).all()
    if link_id not in {link.id for link in links}:
        raise not_found("Guardian")
    if len(links) == 1:
        raise conflict("A student needs at least one guardian. Add the new one first.")
    db.execute(delete(StudentGuardian).where(StudentGuardian.id == link_id))
    audit(db, ctx, "students.guardian_remove", "students", student_id, summary="Removed a guardian")
    after_commit(db, lambda: cache.bump_tenant(ctx.tenant))


class Transfer(Body):
    section_id: uuid.UUID
    roll_no: Annotated[int, Field(ge=1, le=999)] | None = None


@router.put("/students/{student_id}/section", tags=["Students"], dependencies=[require("students.write")])
def change_section(student_id: uuid.UUID, body: Transfer, db: Db, ctx: Member) -> dict[str, Any]:
    student, year = need_student(db, ctx, student_id), current_year(db)
    if student.status != "active":
        raise conflict("Only an active student can be placed in a section.")
    old = db.scalars(select(Enrolment).where(Enrolment.student_id == student_id, Enrolment.academic_year_id == year.id).with_for_update()).first()
    names = section_names(db)
    before = names.get(old.section_id) if old else None
    if old:
        db.delete(old)
        db.flush()
    enrolment = service.place(db, student_id, year, body.section_id, body.roll_no, old.started_on if old else None)
    audit(db, ctx, "students.section", "students", student_id, summary=f"Moved {student.full_name} to {names[body.section_id]}",
          changes={"section": [before, names[body.section_id]]})
    return row_dict(enrolment)


class Leaving(Body):
    status: Literal["withdrawn", "transferred", "alumni"]
    on: date
    reason: Annotated[str, Field(min_length=3, max_length=240)]


@router.post("/students/{student_id}/leave-school", tags=["Students"], status_code=204, dependencies=[require("students.promote")])
def student_leaves(student_id: uuid.UUID, body: Leaving, db: Db, ctx: Member) -> None:
    service.leave_school(db, ctx, need_student(db, ctx, student_id), body.status, body.on, body.reason)


# Promotion -------------------------------------------------------------------------------------------------

class Decision(Body):
    student_id: uuid.UUID
    action: Literal["promote", "retain", "graduate"]
    section_id: uuid.UUID | None = None


class Promotion(Body):
    to_year_id: uuid.UUID
    section_id: uuid.UUID
    decisions: Annotated[list[Decision], Field(min_length=1, max_length=200)]


@router.get("/promotions/{section_id}", tags=["Students"], dependencies=[require("students.promote")])
def promotion_list(section_id: uuid.UUID, db: Db) -> list[dict[str, Any]]:
    return service.suggest_promotions(db, current_year(db), section_id)


@router.post("/promotions", tags=["Students"], dependencies=[require("students.promote")])
def promote(body: Promotion, db: Db, ctx: Member) -> dict[str, int]:
    target = db.get(AcademicYear, body.to_year_id)
    if target is None:
        raise not_found("Academic year")
    return service.promote(db, ctx, current_year(db), target, body.section_id, [d.model_dump() for d in body.decisions])


# UDISE+ preparation ----------------------------------------------------------------------------------------

@router.get("/students-udise/check", tags=["Students"], dependencies=[require("reports.read")])
def udise_check(db: Db, ctx: Member) -> dict[str, Any]:
    """Finds records that are missing details commonly needed for UDISE+. It does not contact UDISE+."""
    needed = {"date_of_birth": "Date of birth", "gender": "Gender", "mother_tongue": "Mother tongue", "pincode": "PIN code", "pen": "PEN"}
    if ctx.can("students.sensitive"):
        needed["social_category"] = "Social category"
    missing = dict.fromkeys(needed.values(), 0)
    rows, total = [], 0
    names = section_names(db)
    for student, section_id in db.execute(select(Student, Enrolment.section_id).join(Enrolment, Enrolment.student_id == Student.id).where(
            Enrolment.academic_year_id == current_year(db).id, Enrolment.status == "enrolled", Student.deleted_at.is_(None), visible_student_filter(db, ctx))
            .order_by(Student.full_name)):
        total += 1
        gaps = [label for name, label in needed.items() if not getattr(student, name)]
        for gap in gaps:
            missing[gap] += 1
        if gaps:
            rows.append({"id": student.id, "name": student.full_name, "admission_no": student.admission_no, "section": names.get(section_id), "missing": gaps})
    return {"total": total, "complete": total - len(rows), "missing": missing, "students": rows[:500]}


# Staff -----------------------------------------------------------------------------------------------------

@router.get("/employees/{employee_id}/profile", tags=["Staff"], dependencies=[require("hr.read")])
def employee_profile(employee_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    from app.modules.academics.models import Subject, TeachingAssignment
    from app.modules.hr.service import leave_balances

    employee = db.get(Employee, employee_id)
    if employee is None or employee.deleted_at:
        raise not_found("Staff member")
    names = section_names(db)
    teaching = [{"section": names.get(t.section_id), "subject": s.name} for t, s in db.execute(
        select(TeachingAssignment, Subject).join(Subject, Subject.id == TeachingAssignment.subject_id).join(
            AcademicYear, AcademicYear.id == TeachingAssignment.academic_year_id).where(
            AcademicYear.is_current, TeachingAssignment.employee_id == employee_id))]
    return {
        "employee": row_dict(employee) | {
            "department": db.scalar(select(Department.name).where(Department.id == employee.department_id)),
            "designation": db.scalar(select(Designation.name).where(Designation.id == employee.designation_id))},
        "service_years": service.service_years(employee), "teaching": sorted(teaching, key=lambda t: t["section"] or ""),
        "history": [row_dict(e) for e in db.scalars(select(EmploymentEvent).where(EmploymentEvent.employee_id == employee_id).order_by(EmploymentEvent.happened_on.desc()))],
        "leave": leave_balances(db, employee_id),
    }


@router.get("/teachers", tags=["Staff"], dependencies=[require("academics.read")])
def teachers(db: Db, request: Request) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in db.execute(select(Employee.id, Employee.full_name, Employee.employee_no, Employee.max_periods_per_week).where(
        Employee.is_teaching, Employee.status == "active", Employee.deleted_at.is_(None)).order_by(Employee.full_name))]


def _employee_rules(db: Session, ctx: Ctx, obj: Employee, values: dict[str, Any]) -> None:
    from app.modules.platform.service import enforce_limit

    if obj.left_on and obj.left_on < obj.joined_on:
        raise invalid("The leaving date is before the joining date.", left_on="Must be later than joining.")
    if db.get(Employee, obj.id) is None:
        enforce_limit(db, "staff")
        obj.employee_no = obj.employee_no or next_number(db, "employee")


def _employee_history(db: Session, ctx: Ctx, obj: Employee, values: dict[str, Any]) -> None:
    if db.scalar(select(func.count(EmploymentEvent.id)).where(EmploymentEvent.employee_id == obj.id)) == 0:
        db.add(EmploymentEvent(employee_id=obj.id, kind="joined", happened_on=obj.joined_on, details="Joined the school"))
    if values.get("status") == "left" and obj.user_id:
        from app.modules.identity.models import Membership

        db.execute(update(Membership).where(Membership.user_id == obj.user_id).values(status="suspended"))
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))


register(router, Resource("employees", Employee, "Staff member", "/employees", "hr.read", "hr.write", search=("full_name", "employee_no", "phone"),
                          order="full_name", filters=("status", "is_teaching", "employment_type"), readonly=("user_id",), before_save=_employee_rules,
                          after_save=_employee_history, columns=("full_name", "employee_no", "designation_id", "department_id", "phone", "status")))
register(router, Resource("guardians", Guardian, "Guardian", "/guardians", "students.read", "students.write", search=("full_name", "phone", "email"),
                          order="full_name", readonly=("user_id",), actions=frozenset({"update"}), columns=("full_name", "phone", "email", "occupation"),
                          scope=lambda db, ctx, query: query if visible_sections(db, ctx) is None else query.where(Guardian.id.in_(
                              select(StudentGuardian.guardian_id).join(Student, Student.id == StudentGuardian.student_id).where(visible_student_filter(db, ctx))))))
register(router, Resource("departments", Department, "Department", "/departments", "academics.read", "hr.write", search=("name",), order="name", columns=("name", "head_id")))
register(router, Resource("designations", Designation, "Designation", "/designations", "academics.read", "hr.write", search=("name",), order="name", columns=("name", "is_teaching")))
register(router, Resource("employment_events", EmploymentEvent, "Employment record", "/employment-events", "hr.read", "hr.write", order="-happened_on",
                          columns=("employee_id", "kind", "happened_on", "details"), actions=frozenset({"create", "update", "delete"})))

__all__ = ["need_section", "router"]
