import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, invalid, not_found
from app.core.sequence import next_number
from app.modules.academics.models import AcademicYear, SchoolClass, Section
from app.modules.people.models import Employee, Enrolment, Guardian, Student, StudentGuardian


def place(db: Session, student_id: uuid.UUID, year: AcademicYear, section_id: uuid.UUID, roll_no: int | None = None,
          started_on: date | None = None) -> Enrolment:
    """Put a student in a section for a year. Takes the next roll number unless one is given."""
    section = db.scalars(select(Section).where(Section.id == section_id).with_for_update()).first()
    if section is None:
        raise invalid("Choose a section from the list.", section_id="Not found.")
    filled = db.scalar(select(func.count(Enrolment.id)).where(Enrolment.section_id == section_id, Enrolment.academic_year_id == year.id,
                                                              Enrolment.status == "enrolled")) or 0
    if filled >= section.capacity:
        raise conflict(f"This section is full ({filled} of {section.capacity} seats). Choose another section or raise its capacity.", "section_full")
    if roll_no is None:
        roll_no = (db.scalar(select(func.max(Enrolment.roll_no)).where(Enrolment.section_id == section_id,
                                                                      Enrolment.academic_year_id == year.id)) or 0) + 1
    elif db.scalar(select(Enrolment.id).where(Enrolment.section_id == section_id, Enrolment.academic_year_id == year.id,
                                              Enrolment.roll_no == roll_no, Enrolment.status == "enrolled", Enrolment.student_id != student_id)):
        raise invalid("That roll number is taken in this section.", roll_no="Already in use.")
    enrolment = Enrolment(academic_year_id=year.id, student_id=student_id, class_id=section.class_id, section_id=section_id,
                          roll_no=roll_no, started_on=started_on or max(year.starts_on, min(date.today(), year.ends_on)))
    db.add(enrolment)
    db.flush()
    return enrolment


def add_guardian(db: Session, student_id: uuid.UUID, data: dict[str, Any], primary: bool) -> Guardian:
    """Reuses a guardian with the same phone and name, so brothers and sisters share one parent record."""
    guardian = None
    if data.get("guardian_id"):
        guardian = db.get(Guardian, data["guardian_id"])
        if guardian is None:
            raise invalid("That guardian was not found.", guardians="Not found.")
    if guardian is None:
        guardian = db.scalars(select(Guardian).where(Guardian.phone == data["phone"], func.lower(Guardian.full_name) == data["full_name"].lower(),
                                                     Guardian.deleted_at.is_(None))).first()
    if guardian is None:
        guardian = Guardian(full_name=data["full_name"], phone=data["phone"], email=data.get("email"), occupation=data.get("occupation") or "",
                            address=data.get("address") or "")
        db.add(guardian)
        db.flush()
    if db.scalar(select(StudentGuardian.id).where(StudentGuardian.student_id == student_id, StudentGuardian.guardian_id == guardian.id)) is None:
        db.add(StudentGuardian(student_id=student_id, guardian_id=guardian.id, relation=data.get("relation") or "guardian", is_primary=primary))
        db.flush()
    return guardian


def check_birth_date(born: date, on: date | None = None) -> None:
    years = ((on or date.today()) - born).days / 365.25
    if not 2 <= years <= 25:
        raise invalid("Check the date of birth.", date_of_birth="Age must be between 2 and 25 years.")


def admit(db: Session, ctx: Ctx | None, data: dict[str, Any]) -> Student:
    """The single way a student record is created: by hand, by import, or from an approved application."""
    from app.modules.academics.service import current_year
    from app.modules.platform.service import enforce_limit

    enforce_limit(db, "students")
    check_birth_date(data["date_of_birth"], data.get("admitted_on"))
    guardians, section_id, roll_no = data.pop("guardians", []), data.pop("section_id", None), data.pop("roll_no", None)
    if not guardians:
        raise invalid("Add at least one parent or guardian.", guardians="This is required.")
    data["admission_no"] = data.get("admission_no") or next_number(db, "admission")
    data["admitted_on"] = data.get("admitted_on") or date.today()
    student = Student(**{k: v for k, v in data.items() if v is not None})
    db.add(student)
    db.flush()
    primary = next((i for i, g in enumerate(guardians) if g.get("is_primary")), 0)
    for index, guardian in enumerate(guardians):
        add_guardian(db, student.id, guardian, index == primary)
    if section_id:
        place(db, student.id, current_year(db), section_id, roll_no)
    audit(db, ctx, "students.create", "students", student.id, summary=f"Admitted {student.full_name}")
    return student


def leave_school(db: Session, ctx: Ctx, student: Student, status: str, on: date, reason: str) -> None:
    if student.status != "active":
        raise conflict(f"{student.full_name} is already marked as {student.status}.")
    student.status, student.left_on, student.leaving_reason = status, on, reason
    for enrolment in db.scalars(select(Enrolment).where(Enrolment.student_id == student.id, Enrolment.status == "enrolled")):
        enrolment.status, enrolment.ended_on = "completed" if status == "alumni" else "left", on
    audit(db, ctx, f"students.{status}", "students", student.id, summary=f"{student.full_name} marked as {status}", changes={"reason": [None, reason]})


def suggest_promotions(db: Session, from_year: AcademicYear, section_id: uuid.UUID) -> list[dict[str, Any]]:
    """Uses the year's report card and the school's promotion rule. The school makes the decision."""
    from app.modules.academics.service import roster, rules_for_class
    from app.modules.attendance.service import summaries
    from app.modules.exams.models import ReportCard

    section = db.get(Section, section_id)
    if section is None:
        raise not_found("Section")
    rules = rules_for_class(db, section.class_id)
    people = roster(db, section_id, from_year.id)
    cards = {c.student_id: c for c in db.scalars(select(ReportCard).where(ReportCard.academic_year_id == from_year.id, ReportCard.section_id == section_id))}
    attendance = summaries(db, [p["id"] for p in people], from_year.starts_on, from_year.ends_on)
    result = []
    for person in people:
        card, percent = cards.get(person["id"]), attendance.get(person["id"], {}).get("percent")
        reasons, suggestion = [], "promote"
        if rules.promotion.requires_pass and (card is None or card.outcome != "pass"):
            suggestion = "review"
            reasons.append("No annual result yet" if card is None else f"Annual result: {card.outcome}")
        if rules.promotion.requires_attendance and percent is not None and percent < rules.attendance.min_percent:
            suggestion = "review"
            reasons.append(f"Attendance {percent}% is below {rules.attendance.min_percent}%")
        result.append(person | {"suggestion": suggestion, "reasons": reasons, "outcome": card.outcome if card else None,
                                "percent": float(card.percent) if card else None, "attendance": percent})
    return result


def promote(db: Session, ctx: Ctx, from_year: AcademicYear, to_year: AcademicYear, section_id: uuid.UUID, decisions: list[dict[str, Any]]) -> dict[str, int]:
    """Closes this year's enrolments and opens next year's. The old rows stay as history."""
    if to_year.starts_on <= from_year.starts_on:
        raise invalid("Choose a later academic year.", to_year_id="Must start after the current one.")
    current = {e.student_id: e for e in db.scalars(select(Enrolment).where(
        Enrolment.academic_year_id == from_year.id, Enrolment.section_id == section_id, Enrolment.status == "enrolled").with_for_update())}
    counts = {"promote": 0, "retain": 0, "graduate": 0}
    from_class = db.get_one(SchoolClass, db.get_one(Section, section_id).class_id)
    for decision in decisions:
        enrolment = current.get(decision["student_id"])
        if enrolment is None:
            raise conflict("A student in this list is no longer enrolled in the section. Reload and try again.")
        action = decision["action"]
        if action == "graduate":
            leave_school(db, ctx, db.get_one(Student, enrolment.student_id), "alumni", from_year.ends_on, "Completed studies")
        else:
            target = db.get(Section, decision["section_id"]) if decision.get("section_id") else None
            if target is None:
                raise invalid("Choose next year's section for every student.", section_id="This is required.")
            target_class = db.get_one(SchoolClass, target.class_id)
            if (action == "promote") != (target_class.level > from_class.level):
                raise invalid(f"{target_class.name} doesn't match “{action}” from {from_class.name}.", section_id="Wrong class.")
            enrolment.status, enrolment.ended_on = "promoted" if action == "promote" else "retained", from_year.ends_on
            db.flush()
            place(db, enrolment.student_id, to_year, target.id, started_on=to_year.starts_on)
        counts[action] += 1
    audit(db, ctx, "students.promote", "sections", section_id, changes={k: [None, v] for k, v in counts.items()},
          summary=f"{from_class.name}: {counts['promote']} promoted, {counts['retain']} retained, {counts['graduate']} completed")
    return counts


def service_years(employee: Employee) -> float:
    return round(((employee.left_on or date.today()) - employee.joined_on) / timedelta(days=365.25), 1)
