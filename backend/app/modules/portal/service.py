"""What families see, and the one-page view of a student that staff see."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import Ctx
from app.core.crud import row_dict
from app.core.errors import not_found
from app.modules.academics.models import AcademicYear
from app.modules.academics.service import section_names
from app.modules.people.models import Enrolment, Student, StudentGuardian


def own_student_ids(db: Session, ctx: Ctx) -> set[uuid.UUID]:
    """The student themself, or a guardian's children. Read fresh each time, so unlinking takes effect at once."""
    ids = {ctx.student_id} if ctx.student_id else set()
    if ctx.guardian_id:
        ids |= set(db.scalars(select(StudentGuardian.student_id).where(StudentGuardian.guardian_id == ctx.guardian_id)))
    return ids


def need_child(db: Session, ctx: Ctx, student_id: uuid.UUID) -> Student:
    student = db.get(Student, student_id) if student_id in own_student_ids(db, ctx) else None
    if student is None or student.deleted_at:
        raise not_found("Student")
    return student


def children_of(db: Session, ctx: Ctx) -> list[dict[str, Any]]:
    names = section_names(db)
    year = db.scalars(select(AcademicYear).where(AcademicYear.is_current)).first()
    rows = db.execute(select(Student, Enrolment.section_id, Enrolment.roll_no).outerjoin(Enrolment, (Enrolment.student_id == Student.id) & (Enrolment.academic_year_id == (year.id if year else None)))
                      .where(Student.id.in_(own_student_ids(db, ctx)), Student.deleted_at.is_(None)).order_by(Student.date_of_birth))
    return [{"id": s.id, "name": s.full_name, "admission_no": s.admission_no, "section": names.get(section), "section_id": section, "roll_no": roll, "photo_file_id": s.photo_file_id, "status": s.status} for s, section, roll in rows]


def attendance_of(db: Session, student: Student) -> dict[str, Any]:
    from app.modules.academics.service import current_year
    from app.modules.attendance.models import AttendanceRecord, StudentLeave
    from app.modules.attendance.service import summaries

    year = current_year(db)
    start, end = year.starts_on, min(date.today(), year.ends_on)
    summary = summaries(db, [student.id], start, end).get(student.id)
    records = [{"date": d, "status": s, "note": n} for d, s, n in db.execute(select(AttendanceRecord.date, AttendanceRecord.status, AttendanceRecord.note).where(
        AttendanceRecord.student_id == student.id, AttendanceRecord.is_daily, AttendanceRecord.date.between(start, end)).order_by(AttendanceRecord.date))]
    return {"summary": summary, "records": records, "year": {"starts_on": year.starts_on, "ends_on": year.ends_on, "name": year.name},
            "leaves": [row_dict(x) for x in db.scalars(select(StudentLeave).where(StudentLeave.student_id == student.id).order_by(StudentLeave.from_date.desc()).limit(30))]}


def results_of(db: Session, student: Student, published_only: bool = True) -> dict[str, Any]:
    from app.modules.exams.models import Exam, ExamPaper, ExamResult, ReportCard, Revaluation

    query = select(ExamResult, Exam).join(Exam, Exam.id == ExamResult.exam_id).where(ExamResult.student_id == student.id)
    if published_only:
        query = query.where(Exam.status == "published")
    papers: dict[tuple[uuid.UUID, str], uuid.UUID] = {}
    rows = db.execute(query.order_by(Exam.published_at.desc().nulls_last())).all()
    for paper in db.scalars(select(ExamPaper).where(ExamPaper.exam_id.in_([e.id for _, e in rows]))):
        papers[paper.exam_id, str(paper.subject_id), str(paper.class_id)] = paper.id  # type: ignore[index]
    asked = {r.paper_id: r for r in db.scalars(select(Revaluation).where(Revaluation.student_id == student.id))}
    results = []
    for result, exam in rows:
        subjects = []
        for subject in result.subjects:
            paper_id = papers.get((exam.id, subject["subject_id"], str(result.class_id)))  # type: ignore[call-overload]
            subjects.append(subject | {"paper_id": paper_id, "recheck": asked[paper_id].status if paper_id in asked else None})
        results.append(row_dict(result) | {"subjects": subjects, "exam": exam.name, "kind": exam.kind, "published_at": exam.published_at})
    cards = select(ReportCard, AcademicYear.name).join(AcademicYear, AcademicYear.id == ReportCard.academic_year_id).where(ReportCard.student_id == student.id)
    if published_only:
        cards = cards.where(ReportCard.is_published)
    return {"exams": results, "report_cards": [row_dict(c, ("tenant_id",)) | {"year": y} for c, y in db.execute(cards.order_by(AcademicYear.starts_on.desc()))]}


def transport_of(db: Session, student: Student) -> dict[str, Any] | None:
    from app.modules.academics.service import current_year
    from app.modules.transport.models import Driver, Route, RouteStop, TransportAllocation, Vehicle, VehiclePosition

    row = db.execute(select(TransportAllocation, Route, RouteStop).join(Route, Route.id == TransportAllocation.route_id).join(RouteStop, RouteStop.id == TransportAllocation.stop_id).where(
        TransportAllocation.student_id == student.id, TransportAllocation.academic_year_id == current_year(db).id, TransportAllocation.is_active)).first()
    if row is None:
        return None
    allocation, route, stop = row
    vehicle, driver = (db.get(Vehicle, route.vehicle_id) if route.vehicle_id else None), (db.get(Driver, route.driver_id) if route.driver_id else None)
    position = db.scalars(select(VehiclePosition).where(VehiclePosition.vehicle_id == vehicle.id)).first() if vehicle else None
    return {"route": route.name, "stop": stop.name, "pickup_at": stop.pickup_at, "drop_at": stop.drop_at, "direction": allocation.direction, "vehicle": vehicle.name if vehicle else None,
            "registration_no": vehicle.registration_no if vehicle else None, "driver": driver.full_name if driver else None, "driver_phone": driver.phone if driver else None, "position": row_dict(position) if position else None}


def achievements_of(db: Session, student: Student) -> list[dict[str, Any]]:
    from app.modules.events.models import Achievement

    return [row_dict(a) for a in db.scalars(select(Achievement).where(Achievement.student_id == student.id).order_by(Achievement.awarded_on.desc()))]


def overview(db: Session, ctx: Ctx, student: Student) -> dict[str, Any]:
    """The rest of a student's page for staff. Each part needs its own permission."""
    from app.modules.library.models import Loan
    from app.modules.library.service import loans
    from app.modules.welfare.models import Incident

    data: dict[str, Any] = {}
    if ctx.can("attendance.read"):
        data["attendance"] = attendance_of(db, student)
    if ctx.can("exams.read"):
        data["results"] = results_of(db, student)
    if ctx.can("fees.read"):
        from app.modules.fees.service import account

        data["fees"] = {k: v for k, v in account(db, student.id).items() if k in ("balance_paise", "due_paise", "overdue_paise")}
    if ctx.can("documents.read"):
        from app.modules.tenancy.files import attachments

        data["documents"] = attachments(db, "students", [student.id]).get(student.id, [])
    if ctx.can("library.read"):
        data["loans"] = loans(db, Loan.student_id == student.id, limit=20)
    if ctx.can("transport.read"):
        data["transport"] = transport_of(db, student)
    if ctx.can("discipline.read"):
        data["incidents"] = [row_dict(i) for i in db.scalars(select(Incident).where(Incident.student_id == student.id).order_by(Incident.happened_on.desc()).limit(30))]
    data["achievements"] = achievements_of(db, student)
    return data


def upcoming(db: Session, student: Student) -> list[dict[str, Any]]:
    """The next few dates that matter to one student: papers, quizzes, homework and holidays."""
    from app.modules.academics.models import CalendarEvent, Subject
    from app.modules.academics.service import current_year
    from app.modules.exams.models import Exam, ExamPaper
    from app.modules.lms.assignments import for_student

    year, today = current_year(db), date.today()
    enrolment = db.scalars(select(Enrolment).where(Enrolment.student_id == student.id, Enrolment.academic_year_id == year.id)).first()
    items: list[dict[str, Any]] = []
    if enrolment:
        items += [{"kind": "exam", "title": f"{subject}, {exam}", "on": day, "link": "exams"} for subject, exam, day in db.execute(select(Subject.name, Exam.name, ExamPaper.date).join(ExamPaper, ExamPaper.subject_id == Subject.id).join(Exam, Exam.id == ExamPaper.exam_id)
                  .where(ExamPaper.class_id == enrolment.class_id, ExamPaper.date >= today, Exam.status != "draft", Exam.academic_year_id == year.id).order_by(ExamPaper.date).limit(6))]
        items += [{"kind": e.kind, "title": e.title, "on": e.starts_on, "link": "calendar"} for e in db.scalars(select(CalendarEvent).where(CalendarEvent.academic_year_id == year.id, CalendarEvent.ends_on >= today, CalendarEvent.staff_only.is_(False),
                  (CalendarEvent.class_id.is_(None)) | (CalendarEvent.class_id == enrolment.class_id)).order_by(CalendarEvent.starts_on).limit(6))]
    items += [{"kind": "homework", "title": a["title"], "on": datetime.fromisoformat(a["due_at"]).astimezone(UTC).date(), "link": "assignments"} for a in for_student(db, student.id) if a["state"] in ("to_do", "returned") and a["due_at"]]
    return sorted(items, key=lambda i: i["on"])[:8]
