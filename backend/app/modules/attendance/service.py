import calendar
import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics import service as academics
from app.modules.academics.models import AcademicYear, SchoolClass, Section
from app.modules.attendance.models import MARKS, AttendanceCorrection, AttendanceRecord, AttendanceSession, StudentLeave
from app.modules.communication.service import notify, notify_families, users_with_permission
from app.modules.people.models import Employee, Student

# How much of a day each mark is worth. Leave counts as absent for the percentage, as schools report it.
WEIGHT = {"present": 1.0, "late": 1.0, "half_day": 0.5, "leave": 0.0, "absent": 0.0}
WORTH = case(*((AttendanceRecord.status == mark, weight) for mark, weight in WEIGHT.items()), else_=0.0)


def summaries(db: Session, student_ids: Iterable[uuid.UUID], start: date, end: date) -> dict[uuid.UUID, dict[str, Any]]:
    """Counts of each mark and the attendance percentage, from daily roll calls only."""
    result: dict[uuid.UUID, dict[str, Any]] = {}
    for student_id, status, count in db.execute(
            select(AttendanceRecord.student_id, AttendanceRecord.status, func.count()).where(
                AttendanceRecord.student_id.in_(set(student_ids)), AttendanceRecord.is_daily, AttendanceRecord.date.between(start, end))
            .group_by(AttendanceRecord.student_id, AttendanceRecord.status)):
        result.setdefault(student_id, dict.fromkeys(MARKS, 0))[status] = count
    for counts in result.values():
        days = sum(counts[mark] for mark in MARKS)
        counts["days"] = days
        counts["percent"] = round(sum(counts[mark] * WEIGHT[mark] for mark in MARKS) * 100 / days, 1) if days else None
    return result


def _leave_on(db: Session, student_ids: Iterable[uuid.UUID], day: date) -> set[uuid.UUID]:
    return set(db.scalars(select(StudentLeave.student_id).where(StudentLeave.student_id.in_(set(student_ids)), StudentLeave.status == "approved",
                                                                StudentLeave.from_date <= day, StudentLeave.to_date >= day)))


def sheet(db: Session, ctx: Ctx, section_id: uuid.UUID, day: date, period_id: uuid.UUID | None) -> dict[str, Any]:
    """The roll-call screen: everyone present unless already marked or on approved leave."""
    academics.need_section(db, ctx, section_id)
    year = academics.current_year(db)
    people = academics.roster(db, section_id, year.id)
    session = _session(db, section_id, day, period_id)
    records = {r.student_id: r for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id == session.id))} if session else {}
    on_leave = _leave_on(db, [p["id"] for p in people], day)
    problem = _why_not(db, ctx, year, day, session)
    return {
        "date": day, "section": academics.section_names(db, [section_id])[section_id], "marked": session is not None,
        "marked_at": session.marked_at if session else None, "editable": problem is None, "reason": problem,
        "can_request_correction": session is not None and problem is not None,
        "students": [p | {"status": records[p["id"]].status if p["id"] in records else ("leave" if p["id"] in on_leave else "present"),
                          "record_id": records[p["id"]].id if p["id"] in records else None,
                          "note": records[p["id"]].note if p["id"] in records else "", "on_leave": p["id"] in on_leave} for p in people],
    }


def _session(db: Session, section_id: uuid.UUID, day: date, period_id: uuid.UUID | None, lock: bool = False) -> AttendanceSession | None:
    query = select(AttendanceSession).where(AttendanceSession.section_id == section_id, AttendanceSession.date == day,
                                            AttendanceSession.period_id == period_id if period_id else AttendanceSession.period_id.is_(None))
    return db.scalars(query.with_for_update() if lock else query).first()


def _why_not(db: Session, ctx: Ctx, year: AcademicYear, day: date, session: AttendanceSession | None) -> str | None:
    """Why attendance can't be changed for this day, or None if it can."""
    from app.modules.tenancy.router import school_settings

    today = date.today()
    if day > today:
        return "Attendance can't be marked for a future date."
    if not year.starts_on <= day <= year.ends_on:
        return f"This date is outside the {year.name} academic year."
    if ctx.can("attendance.approve"):
        return None
    if day not in academics.working_days(db, year, day, day):
        return "The school calendar shows a holiday on this day."
    window = int(school_settings(db)["attendance_edit_days"])
    if (today - day).days > window:
        return f"Attendance can be changed for {window} days. Ask for a correction instead."
    if session and session.is_locked:
        return "Attendance for this day is locked."
    return None


def mark(db: Session, ctx: Ctx, section_id: uuid.UUID, day: date, period_id: uuid.UUID | None, subject_id: uuid.UUID | None,
         marks: list[dict[str, Any]]) -> dict[str, Any]:
    section = academics.need_section(db, ctx, section_id)
    year = academics.current_year(db)
    people = {p["id"]: p for p in academics.roster(db, section_id, year.id)}
    if not people:
        raise conflict("This section has no students yet.")
    given = {m["student_id"]: m for m in marks}
    if set(given) - set(people):
        raise invalid("The class list has changed. Reload the page and try again.", marks="A student is no longer in this section.")
    # Serialises two teachers opening the same roll call at once.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"attendance:{section_id}:{day}:{period_id}"))))
    session = _session(db, section_id, day, period_id, lock=True)
    if problem := _why_not(db, ctx, year, day, session):
        raise conflict(problem)
    if session is None:
        session = AttendanceSession(academic_year_id=year.id, section_id=section_id, date=day, period_id=period_id, subject_id=subject_id,
                                    marked_by=ctx.user_id, marked_at=datetime.now(UTC))
        db.add(session)
    else:
        session.marked_by, session.marked_at = ctx.user_id, datetime.now(UTC)
    db.flush()
    existing = {r.student_id: r for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id == session.id))}
    on_leave = _leave_on(db, people, day)
    newly_absent, changes = [], {}
    for student_id, person in people.items():
        entry = given.get(student_id, {})
        status = entry.get("status") or ("leave" if student_id in on_leave else "present")
        record = existing.get(student_id)
        before = record.status if record else None
        if record is None:
            record = AttendanceRecord(session_id=session.id, student_id=student_id, date=day, is_daily=period_id is None)
            db.add(record)
        record.status, record.note, record.minutes_late = status, entry.get("note") or "", entry.get("minutes_late") or 0
        if before and before != status:
            changes[person["full_name"]] = [before, status]
        if status == "absent" and before != "absent":
            newly_absent.append(student_id)
    db.flush()
    counts = {m: 0 for m in MARKS}
    for record in db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id == session.id)):
        counts[record.status] += 1
    name = academics.section_names(db, [section.id])[section.id]
    audit(db, ctx, "attendance.mark", "attendance_sessions", session.id, changes=changes,
          summary=f"{name}, {day:%d %b}: {counts['absent']} absent of {len(people)}")
    if newly_absent and period_id is None and day == date.today():
        notify_families(db, newly_absent, "absence", "{student} is absent today",
                        f"{{student}} was marked absent on {day:%d %B %Y}. If this is a mistake, please contact the school.", "/family/attendance")
    return {"session_id": session.id, "counts": counts, "alerts": len(newly_absent) if day == date.today() and period_id is None else 0}


def request_correction(db: Session, ctx: Ctx, record_id: uuid.UUID, status: str, reason: str) -> AttendanceCorrection:
    record = db.get(AttendanceRecord, record_id)
    if record is None:
        raise not_found("Attendance record")
    session = db.get_one(AttendanceSession, record.session_id)
    academics.need_section(db, ctx, session.section_id)
    if record.status == status:
        raise invalid("That is already the recorded status.", new_status="No change.")
    if db.scalar(select(AttendanceCorrection.id).where(AttendanceCorrection.record_id == record_id, AttendanceCorrection.status == "pending")):
        raise conflict("A correction for this record is already waiting.")
    correction = AttendanceCorrection(record_id=record_id, old_status=record.status, new_status=status, reason=reason, requested_by=ctx.user_id)
    db.add(correction)
    db.flush()
    student = db.get_one(Student, record.student_id)
    notify(db, users_with_permission(db, "attendance.approve"), "approval", f"Attendance correction: {student.full_name}",
           f"{record.date:%d %b}: {record.status} to {status}. {reason}", "/app/attendance/corrections")
    audit(db, ctx, "attendance.correction_request", "attendance_records", record_id, summary=f"Asked to change {student.full_name} to {status}")
    return correction


def decide_correction(db: Session, ctx: Ctx, correction_id: uuid.UUID, approve: bool) -> AttendanceCorrection:
    correction = db.scalars(select(AttendanceCorrection).where(AttendanceCorrection.id == correction_id).with_for_update()).first()
    if correction is None or correction.status != "pending":
        raise conflict("This correction has already been decided.")
    if correction.requested_by == ctx.user_id:
        raise forbidden("Someone else must approve a correction you asked for.")
    correction.status, correction.decided_by, correction.decided_at = "approved" if approve else "rejected", ctx.user_id, datetime.now(UTC)
    record = db.get_one(AttendanceRecord, correction.record_id)
    if approve:
        record.status = correction.new_status
    notify(db, [correction.requested_by], "general", f"Attendance correction {correction.status}", correction.reason, "/app/attendance")
    audit(db, ctx, "attendance.correction", "attendance_records", record.id, summary=f"Correction {correction.status}",
          changes={"status": [correction.old_status, correction.new_status]} if approve else {})
    return correction


def register_month(db: Session, ctx: Ctx, section_id: uuid.UUID, month: date) -> dict[str, Any]:
    """The monthly attendance register: one row per student, one column per working day."""
    academics.need_section(db, ctx, section_id)
    year = academics.current_year(db)
    start = max(month.replace(day=1), year.starts_on)
    end = min(month.replace(day=calendar.monthrange(month.year, month.month)[1]), year.ends_on)
    people = academics.roster(db, section_id, year.id)
    if start > end:
        return {"days": [], "students": [p | {"marks": {}} for p in people], "month": month}
    marks: dict[uuid.UUID, dict[str, str]] = {}
    for student_id, day, status in db.execute(select(AttendanceRecord.student_id, AttendanceRecord.date, AttendanceRecord.status).where(
            AttendanceRecord.student_id.in_([p["id"] for p in people]), AttendanceRecord.is_daily, AttendanceRecord.date.between(start, end))):
        marks.setdefault(student_id, {})[day.isoformat()] = status
    totals = summaries(db, [p["id"] for p in people], start, end)
    days = academics.working_days(db, year, start, end)
    marked = {d for row in marks.values() for d in row}
    return {"month": month, "days": sorted({d.isoformat() for d in days} | marked), "marked_days": sorted(marked),
            "students": [p | {"marks": marks.get(p["id"], {}), "summary": totals.get(p["id"])} for p in people]}


def day_overview(db: Session, ctx: Ctx, day: date) -> list[dict[str, Any]]:
    """Which sections have been marked, and how many are absent."""
    year = academics.current_year(db)
    allowed = academics.visible_sections(db, ctx)
    names = academics.section_names(db)
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for section_id, status, count in db.execute(
            select(AttendanceSession.section_id, AttendanceRecord.status, func.count()).join(AttendanceRecord, AttendanceRecord.session_id == AttendanceSession.id)
            .where(AttendanceSession.date == day, AttendanceSession.period_id.is_(None)).group_by(AttendanceSession.section_id, AttendanceRecord.status)):
        counts.setdefault(section_id, dict.fromkeys(MARKS, 0))[status] = count
    from app.modules.people.models import Enrolment

    sizes = dict(db.execute(select(Enrolment.section_id, func.count()).where(Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled")
                            .group_by(Enrolment.section_id)).tuples().all())
    order = db.execute(select(Section.id, Section.class_teacher_id).join(SchoolClass, SchoolClass.id == Section.class_id)
                       .order_by(SchoolClass.level, Section.position, Section.name)).all()
    teachers = {e.id: e.full_name for e in db.execute(select(Employee.id, Employee.full_name))}
    return [{"section_id": section_id, "section": names[section_id], "students": sizes[section_id], "marked": section_id in counts,
             "class_teacher": teachers.get(teacher_id) if teacher_id else None, **counts.get(section_id, dict.fromkeys(MARKS, 0))}
            for section_id, teacher_id in order if sizes.get(section_id) and (allowed is None or section_id in allowed)]


def trend(db: Session, start: date, end: date, section_ids: Iterable[uuid.UUID] | None = None) -> list[dict[str, Any]]:
    query = select(AttendanceRecord.date, func.count(), func.sum(WORTH)).where(AttendanceRecord.is_daily, AttendanceRecord.date.between(start, end))
    if section_ids is not None:
        query = query.join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id).where(AttendanceSession.section_id.in_(set(section_ids)))
    return [{"date": day, "percent": round(float(worth) * 100 / total, 1), "students": total}
            for day, total, worth in db.execute(query.group_by(AttendanceRecord.date).order_by(AttendanceRecord.date))]


def request_leave(db: Session, user_id: uuid.UUID, student: Student, start: date, end: date, reason: str) -> StudentLeave:
    if end < start:
        raise invalid("The last day is before the first day.", to_date="Must not be earlier.")
    if (end - start).days > 60:
        raise invalid("For leave longer than 60 days, please contact the school.", to_date="Too long.")
    if start < date.today() - timedelta(days=7):
        raise invalid("Leave can be requested up to a week after the absence.", from_date="Too far in the past.")
    if db.scalar(select(StudentLeave.id).where(StudentLeave.student_id == student.id, StudentLeave.status.in_(("pending", "approved")),
                                               StudentLeave.from_date <= end, StudentLeave.to_date >= start)):
        raise conflict("There is already a leave request for some of these days.")
    leave = StudentLeave(student_id=student.id, from_date=start, to_date=end, reason=reason, requested_by=user_id)
    db.add(leave)
    db.flush()
    from app.modules.people.models import Enrolment

    teacher = db.scalar(select(Employee.user_id).join(Section, Section.class_teacher_id == Employee.id).join(
        Enrolment, Enrolment.section_id == Section.id).where(Enrolment.student_id == student.id, Enrolment.status == "enrolled"))
    notify(db, [teacher] if teacher else users_with_permission(db, "attendance.approve"), "approval", f"Leave request: {student.full_name}",
           f"{start:%d %b} to {end:%d %b}. {reason}", "/app/attendance/leave")
    return leave


def decide_leave(db: Session, ctx: Ctx, leave_id: uuid.UUID, approve: bool, note: str) -> StudentLeave:
    leave = db.scalars(select(StudentLeave).where(StudentLeave.id == leave_id).with_for_update()).first()
    if leave is None:
        raise not_found("Leave request")
    student = academics.need_student(db, ctx, leave.student_id)
    if leave.status != "pending":
        raise conflict("This request has already been decided.")
    leave.status, leave.decided_by, leave.decided_at, leave.decision_note = "approved" if approve else "rejected", ctx.user_id, datetime.now(UTC), note
    if approve:
        # Days already marked absent become leave.
        for record in db.scalars(select(AttendanceRecord).where(AttendanceRecord.student_id == student.id, AttendanceRecord.status == "absent",
                                                                AttendanceRecord.date.between(leave.from_date, leave.to_date))):
            record.status = "leave"
    notify_families(db, [student.id], "leave_decision", f"Leave {leave.status} for {{student}}",
                    f"{leave.from_date:%d %b} to {leave.to_date:%d %b}. {note}".strip(), "/family/attendance")
    audit(db, ctx, "attendance.leave", "student_leaves", leave.id, summary=f"Leave {leave.status} for {student.full_name}")
    return leave
