import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, invalid, not_found
from app.modules.academics.models import ClassSubject, Room, Section, Subject, TeachingAssignment
from app.modules.academics.service import current_year, section_names
from app.modules.attendance.models import StaffAttendance
from app.modules.communication.service import notify
from app.modules.people.models import Employee
from app.modules.timetable.models import Period, Substitution, Timetable, TimetableEntry

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def published(db: Session) -> Timetable | None:
    return db.scalars(select(Timetable).where(Timetable.academic_year_id == current_year(db).id, Timetable.status == "published")).first()


def need_draft(db: Session, timetable_id: uuid.UUID) -> Timetable:
    timetable = db.get(Timetable, timetable_id)
    if timetable is None:
        raise not_found("Timetable")
    if timetable.status != "draft":
        raise conflict("A published timetable can't be edited. Copy it to a new draft.")
    return timetable


def entries(db: Session, timetable_id: uuid.UUID, **where: Any) -> list[dict[str, Any]]:
    query = (select(TimetableEntry, Subject.name, Subject.color, Employee.full_name, Room.name.label("room")).join(Subject, Subject.id == TimetableEntry.subject_id)
             .outerjoin(Employee, Employee.id == TimetableEntry.employee_id).outerjoin(Room, Room.id == TimetableEntry.room_id)
             .where(TimetableEntry.timetable_id == timetable_id))
    for name, value in where.items():
        query = query.where(getattr(TimetableEntry, name) == value)
    names = section_names(db)
    return [{"id": e.id, "section_id": e.section_id, "section": names.get(e.section_id), "weekday": e.weekday, "period_id": e.period_id, "subject_id": e.subject_id,
             "subject": subject, "color": color, "employee_id": e.employee_id, "teacher": teacher, "room_id": e.room_id, "room": room}
            for e, subject, color, teacher, room in db.execute(query)]


def check_slot(db: Session, timetable_id: uuid.UUID, values: dict[str, Any], ignore: uuid.UUID | None = None) -> None:
    """Explains a clash in words. The unique constraints are the final guard."""
    period = db.get(Period, values["period_id"])
    if period is None or period.is_break:
        raise invalid("Choose a teaching period.", period_id="Not a teaching period.")
    names = section_names(db)
    if values["section_id"] not in names:
        raise invalid("Choose a section.", section_id="Not found.")
    base = select(TimetableEntry).where(TimetableEntry.timetable_id == timetable_id, TimetableEntry.weekday == values["weekday"], TimetableEntry.period_id == values["period_id"])
    if ignore:
        base = base.where(TimetableEntry.id != ignore)
    slot = f"{DAYS[values['weekday']]}, {period.name}"
    for other in db.scalars(base):
        if other.section_id == values["section_id"]:
            raise conflict(f"{names[other.section_id]} already has a lesson on {slot}.", "section_clash")
        if values.get("employee_id") and other.employee_id == values["employee_id"]:
            raise conflict(f"{db.get_one(Employee, other.employee_id).full_name} is teaching {names[other.section_id]} on {slot}.", "teacher_clash")
        if values.get("room_id") and other.room_id == values["room_id"]:
            raise conflict(f"{db.get_one(Room, other.room_id).name} is used by {names[other.section_id]} on {slot}.", "room_clash")
    section = db.get_one(Section, values["section_id"])
    if db.scalar(select(ClassSubject.id).where(ClassSubject.class_id == section.class_id, ClassSubject.subject_id == values["subject_id"])) is None:
        raise invalid("This subject isn't taught in this class.", subject_id="Not in this class.")


def issues(db: Session, timetable_id: uuid.UUID) -> list[dict[str, str]]:
    """Things to look at before publishing. Warnings only: the school decides."""
    year = current_year(db)
    rows = entries(db, timetable_id)
    placed: dict[tuple[uuid.UUID, uuid.UUID], int] = defaultdict(int)
    load: dict[uuid.UUID, int] = defaultdict(int)
    found: list[dict[str, str]] = []
    for row in rows:
        placed[row["section_id"], row["subject_id"]] += 1
        if row["employee_id"]:
            load[row["employee_id"]] += 1
        else:
            found.append({"level": "warning", "text": f"{row['section']}: {row['subject']} on {DAYS[row['weekday']]} has no teacher"})
    names = section_names(db)
    needed = db.execute(select(Section.id, ClassSubject.subject_id, ClassSubject.periods_per_week, Subject.name).join(ClassSubject, ClassSubject.class_id == Section.class_id)
                        .join(Subject, Subject.id == ClassSubject.subject_id)).all()
    used = {r["section_id"] for r in rows}
    for section_id, subject_id, wanted, subject in needed:
        have = placed[section_id, subject_id]
        if section_id in used and have != wanted:
            found.append({"level": "warning" if have < wanted else "note", "text": f"{names[section_id]}: {subject} has {have} of {wanted} periods"})
    limits = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_(load)))}
    for employee_id, count in load.items():
        if count > limits[employee_id].max_periods_per_week:
            found.append({"level": "warning", "text": f"{limits[employee_id].full_name} has {count} periods, over the limit of {limits[employee_id].max_periods_per_week}"})
    assigned = {(t.section_id, t.subject_id, t.employee_id) for t in db.scalars(select(TeachingAssignment).where(TeachingAssignment.academic_year_id == year.id))}
    for row in rows:
        if row["employee_id"] and (row["section_id"], row["subject_id"], row["employee_id"]) not in assigned:
            found.append({"level": "note", "text": f"{row['teacher']} isn't assigned to teach {row['subject']} in {row['section']}"})
    return sorted({(f["level"], f["text"]): f for f in found}.values(), key=lambda f: (f["level"] != "warning", f["text"]))


def fill(db: Session, ctx: Ctx, timetable_id: uuid.UUID, weekdays: list[int]) -> dict[str, Any]:
    """Places each section's missing lessons in free slots.

    Hardest first: subjects taught by the busiest teachers. Each subject is spread across the week before
    it repeats on a day. Lessons already placed are never moved, so staff can fix key slots by hand first.
    """
    need_draft(db, timetable_id)
    year = current_year(db)
    periods = list(db.scalars(select(Period).where(Period.is_break.is_(False)).order_by(Period.position)))
    if not periods:
        raise conflict("Add the school's periods first.")
    teacher_of = {(t.section_id, t.subject_id): t.employee_id for t in db.scalars(select(TeachingAssignment).where(TeachingAssignment.academic_year_id == year.id))}
    limits = dict(db.execute(select(Employee.id, Employee.max_periods_per_week)).tuples().all())
    busy_section, busy_teacher, busy_room = set(), set(), set()
    per_day: dict[tuple[uuid.UUID, uuid.UUID, int], int] = defaultdict(int)
    placed: dict[tuple[uuid.UUID, uuid.UUID], int] = defaultdict(int)
    load: dict[uuid.UUID, int] = defaultdict(int)
    for e in db.scalars(select(TimetableEntry).where(TimetableEntry.timetable_id == timetable_id)):
        slot = (e.weekday, e.period_id)
        busy_section.add((e.section_id, *slot))
        per_day[e.section_id, e.subject_id, e.weekday] += 1
        placed[e.section_id, e.subject_id] += 1
        if e.employee_id:
            busy_teacher.add((e.employee_id, *slot))
            load[e.employee_id] += 1
        if e.room_id:
            busy_room.add((e.room_id, *slot))
    demand = [(section_id, room_id, subject_id, wanted - placed[section_id, subject_id]) for section_id, room_id, subject_id, wanted in db.execute(
        select(Section.id, Section.room_id, ClassSubject.subject_id, ClassSubject.periods_per_week).join(ClassSubject, ClassSubject.class_id == Section.class_id))
        if wanted > placed[section_id, subject_id]]
    total_load: dict[uuid.UUID, int] = defaultdict(int)
    for section_id, _, subject_id, wanted in demand:
        if teacher := teacher_of.get((section_id, subject_id)):
            total_load[teacher] += wanted
    demand.sort(key=lambda d: (-total_load.get(teacher_of.get((d[0], d[2])), 0), -d[3], str(d[0])))  # type: ignore[arg-type]
    added, missed = 0, []
    for section_id, room_id, subject_id, wanted in demand:
        teacher = teacher_of.get((section_id, subject_id))
        for _ in range(wanted):
            free = [(per_day[section_id, subject_id, day], sum(1 for p in periods if (section_id, day, p.id) in busy_section), index, day, period)
                    for day in weekdays for index, period in enumerate(periods)
                    if (section_id, day, period.id) not in busy_section and (teacher is None or (teacher, day, period.id) not in busy_teacher)]
            if not free or (teacher and load[teacher] >= limits.get(teacher, 99)):
                missed.append((section_id, subject_id))
                continue
            _, _, _, day, period = min(free, key=lambda f: f[:3])
            slot = (day, period.id)
            room = room_id if room_id and (room_id, *slot) not in busy_room else None
            db.add(TimetableEntry(timetable_id=timetable_id, section_id=section_id, weekday=day, period_id=period.id, subject_id=subject_id, employee_id=teacher, room_id=room))
            busy_section.add((section_id, *slot))
            per_day[section_id, subject_id, day] += 1
            added += 1
            if teacher:
                busy_teacher.add((teacher, *slot))
                load[teacher] += 1
            if room:
                busy_room.add((room, *slot))
    db.flush()
    audit(db, ctx, "timetable.fill", "timetables", timetable_id, summary=f"Placed {added} lessons automatically, {len(missed)} could not be placed")
    return {"added": added, "missed": len(missed)}


def publish(db: Session, ctx: Ctx, timetable_id: uuid.UUID) -> Timetable:
    timetable = need_draft(db, timetable_id)
    if not entries(db, timetable_id):
        raise conflict("This timetable is empty.")
    db.execute(update(Timetable).where(Timetable.academic_year_id == timetable.academic_year_id, Timetable.status == "published").values(status="archived"))
    timetable.status, timetable.published_at, timetable.published_by = "published", datetime.now(UTC), ctx.user_id
    db.flush()
    teachers = db.scalars(select(Employee.user_id).where(Employee.id.in_(select(TimetableEntry.employee_id).where(TimetableEntry.timetable_id == timetable_id))))
    notify(db, teachers, "timetable_change", "A new timetable is in use", timetable.name, "/app/timetable")
    audit(db, ctx, "timetable.publish", "timetables", timetable.id, summary=f"Published {timetable.name}")
    return timetable


def copy(db: Session, ctx: Ctx, source_id: uuid.UUID, name: str) -> Timetable:
    source = db.get(Timetable, source_id)
    if source is None:
        raise not_found("Timetable")
    fresh = Timetable(academic_year_id=current_year(db).id, name=name)
    db.add(fresh)
    db.flush()
    for e in list(db.scalars(select(TimetableEntry).where(TimetableEntry.timetable_id == source_id))):
        db.add(TimetableEntry(timetable_id=fresh.id, section_id=e.section_id, weekday=e.weekday, period_id=e.period_id, subject_id=e.subject_id,
                              employee_id=e.employee_id, room_id=e.room_id))
    db.flush()
    audit(db, ctx, "timetable.copy", "timetables", fresh.id, summary=f"Copied {source.name} to {name}")
    return fresh


def day_lessons(db: Session, day: date, *, section_id: uuid.UUID | None = None, employee_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """The lessons on one date, with substitutions applied."""
    timetable = published(db)
    if timetable is None:
        return []
    periods = {p.id: p for p in db.scalars(select(Period))}
    where: dict[str, Any] = {"weekday": day.weekday()}
    if section_id:
        where["section_id"] = section_id
    rows = entries(db, timetable.id, **where)
    changes = {s.entry_id: s for s in db.scalars(select(Substitution).where(Substitution.date == day))}
    names = dict(db.execute(select(Employee.id, Employee.full_name)).tuples().all())
    result = []
    for row in rows:
        period, change = periods[row["period_id"]], changes.get(row["id"])
        row |= {"period": period.name, "position": period.position, "starts_at": period.starts_at, "ends_at": period.ends_at, "substitute": None, "is_substitution": False}
        if change:
            row |= {"substitute": names.get(change.substitute_id), "is_substitution": True, "note": change.note}
        teaching = change.substitute_id if change else row["employee_id"]
        if employee_id is None or teaching == employee_id:
            result.append(row)
    return sorted(result, key=lambda r: r["position"])


def cover_needed(db: Session, day: date) -> list[dict[str, Any]]:
    """Lessons whose teacher is away that day, with free teachers suggested: same subject first, then lightest day."""
    from app.modules.hr.models import LeaveRequest

    timetable = published(db)
    if timetable is None:
        return []
    away = set(db.scalars(select(StaffAttendance.employee_id).where(StaffAttendance.date == day, StaffAttendance.status.in_(("absent", "leave")))))
    away |= set(db.scalars(select(LeaveRequest.employee_id).where(LeaveRequest.status == "approved", LeaveRequest.from_date <= day, LeaveRequest.to_date >= day)))
    rows = entries(db, timetable.id, weekday=day.weekday())
    changes = {s.entry_id: s for s in db.scalars(select(Substitution).where(Substitution.date == day))}
    busy = {(r["employee_id"], r["period_id"]) for r in rows} | {(s.substitute_id, r["period_id"]) for r in rows if (s := changes.get(r["id"]))}
    teachers = db.execute(select(Employee.id, Employee.full_name).where(Employee.is_teaching, Employee.status == "active", Employee.deleted_at.is_(None))).all()
    subjects: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for employee_id, subject_id in db.execute(select(TeachingAssignment.employee_id, TeachingAssignment.subject_id)):
        subjects[employee_id].add(subject_id)
    lessons_today: dict[Any, int] = defaultdict(int)
    for employee_id, _ in busy:
        lessons_today[employee_id] += 1
    periods = {p.id: p for p in db.scalars(select(Period))}
    names = {t.id: t.full_name for t in teachers}
    result = []
    for row in rows:
        if row["employee_id"] not in away:
            continue
        free = [t for t in teachers if t.id not in away and (t.id, row["period_id"]) not in busy]
        free.sort(key=lambda t: (row["subject_id"] not in subjects[t.id], lessons_today[t.id], t.full_name))
        change = changes.get(row["id"])
        result.append(row | {"period": periods[row["period_id"]].name, "position": periods[row["period_id"]].position, "substitute_id": change.substitute_id if change else None,
                             "substitute": names.get(change.substitute_id) if change else None,
                             "suggestions": [{"id": t.id, "name": t.full_name, "same_subject": row["subject_id"] in subjects[t.id], "lessons": lessons_today[t.id]} for t in free[:6]]})
    return sorted(result, key=lambda r: (r["position"], r["section"]))


def assign_cover(db: Session, ctx: Ctx, entry_id: uuid.UUID, day: date, substitute_id: uuid.UUID, note: str) -> Substitution:
    entry = db.get(TimetableEntry, entry_id)
    if entry is None or entry.weekday != day.weekday():
        raise not_found("Lesson on that date")
    substitute = db.get(Employee, substitute_id)
    if substitute is None or substitute.status != "active":
        raise invalid("Choose an available teacher.", substitute_id="Not available.")
    teaching = db.scalar(select(TimetableEntry.id).where(TimetableEntry.timetable_id == entry.timetable_id, TimetableEntry.weekday == entry.weekday,
                                                         TimetableEntry.period_id == entry.period_id, TimetableEntry.employee_id == substitute_id))
    covering = db.scalar(select(Substitution.id).join(TimetableEntry, TimetableEntry.id == Substitution.entry_id).where(
        Substitution.date == day, Substitution.substitute_id == substitute_id, TimetableEntry.period_id == entry.period_id, Substitution.entry_id != entry_id))
    if teaching or covering:
        raise conflict(f"{substitute.full_name} already has a lesson in that period.", "teacher_clash")
    row = db.scalars(select(Substitution).where(Substitution.entry_id == entry_id, Substitution.date == day)).first() or Substitution(entry_id=entry_id, date=day)
    row.absent_employee_id, row.substitute_id, row.note = entry.employee_id, substitute_id, note
    db.add(row)
    db.flush()
    name = section_names(db, [entry.section_id])[entry.section_id]
    notify(db, [substitute.user_id], "timetable_change", f"You are covering {name} on {day:%d %b}", note, "/app/timetable")
    audit(db, ctx, "timetable.substitute", "timetable_entries", entry_id, summary=f"{substitute.full_name} covers {name} on {day:%d %b}")
    return row
