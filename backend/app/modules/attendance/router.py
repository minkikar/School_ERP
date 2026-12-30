import uuid
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.audit import audit
from app.core.context import Db, Member, require
from app.core.crud import row_dict
from app.core.export import table_response
from app.modules.academics import service as academics
from app.modules.attendance import service
from app.modules.attendance.models import AttendanceCorrection, AttendanceRecord, AttendanceSession, StudentLeave
from app.modules.identity.models import User
from app.modules.people.models import Enrolment, Student

router = APIRouter(prefix="/attendance", tags=["Attendance"])
Mark = Literal["present", "absent", "late", "half_day", "leave"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StudentMark(Body):
    student_id: uuid.UUID
    status: Mark
    note: Annotated[str, Field(max_length=160)] = ""
    minutes_late: Annotated[int, Field(ge=0, le=600)] = 0


class RollCall(Body):
    section_id: uuid.UUID
    date: date
    period_id: uuid.UUID | None = None
    subject_id: uuid.UUID | None = None
    # Only the exceptions are needed. Anyone not listed is present, or on leave if leave was approved.
    marks: Annotated[list[StudentMark], Field(max_length=300)] = []


class Correction(Body):
    record_id: uuid.UUID
    new_status: Mark
    reason: Annotated[str, Field(min_length=5, max_length=300)]


class Decision(Body):
    approve: bool
    note: Annotated[str, Field(max_length=300)] = ""


@router.get("/day", dependencies=[require("attendance.read")])
def day(db: Db, ctx: Member, on: date | None = None) -> list[dict[str, Any]]:
    return service.day_overview(db, ctx, on or date.today())


@router.get("/sheet", dependencies=[require("attendance.read")])
def sheet(section_id: uuid.UUID, db: Db, ctx: Member, on: date | None = None, period_id: uuid.UUID | None = None) -> dict[str, Any]:
    return service.sheet(db, ctx, section_id, on or date.today(), period_id)


@router.post("/sheet", dependencies=[require("attendance.mark")])
def mark(body: RollCall, db: Db, ctx: Member) -> dict[str, Any]:
    return service.mark(db, ctx, body.section_id, body.date, body.period_id, body.subject_id, [m.model_dump() for m in body.marks])


@router.get("/register", dependencies=[require("attendance.read")])
def month_register(section_id: uuid.UUID, month: date, db: Db, ctx: Member) -> dict[str, Any]:
    return service.register_month(db, ctx, section_id, month)


SHORT = {"present": "P", "absent": "A", "late": "L", "half_day": "H", "leave": "E"}


@router.get("/register/export", dependencies=[require("attendance.read")])
def export_register(section_id: uuid.UUID, month: date, db: Db, ctx: Member, format: Literal["xlsx", "csv"] = "xlsx") -> Response:
    data = service.register_month(db, ctx, section_id, month)
    name = academics.section_names(db, [section_id])[section_id]
    rows = [[s["roll_no"], s["full_name"], *(SHORT.get(s["marks"].get(d, ""), "") for d in data["days"]),
             (s.get("summary") or {}).get("days"), (s.get("summary") or {}).get("percent")] for s in data["students"]]
    audit(db, ctx, "attendance.export", "sections", section_id, summary=f"Exported {name}, {month:%B %Y}")
    return table_response(f"Attendance {name} {month:%b %Y}", ["Roll", "Name", *(d[8:] for d in data["days"]), "Days", "Percent"], rows, format)


@router.get("/trend", dependencies=[require("attendance.read")])
def trend(db: Db, ctx: Member, days: Annotated[int, Query(ge=5, le=366)] = 30) -> list[dict[str, Any]]:
    return service.trend(db, date.today() - timedelta(days=days), date.today(), academics.visible_sections(db, ctx))


@router.get("/shortage", dependencies=[require("attendance.read")])
def shortage(db: Db, ctx: Member, below: Annotated[int, Query(ge=1, le=100)] = 75) -> list[dict[str, Any]]:
    """Students under a percentage for the year so far."""
    year, names = academics.current_year(db), academics.section_names(db)
    people = db.execute(select(Student.id, Student.full_name, Enrolment.section_id, Enrolment.roll_no).join(Enrolment, Enrolment.student_id == Student.id)
                        .where(Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled", academics.visible_student_filter(db, ctx))).all()
    totals = service.summaries(db, [p.id for p in people], year.starts_on, date.today())
    rows = [{"id": p.id, "name": p.full_name, "section": names[p.section_id], "roll_no": p.roll_no, **totals[p.id]}
            for p in people if p.id in totals and totals[p.id]["percent"] < below]
    return sorted(rows, key=lambda r: r["percent"])


@router.get("/corrections", dependencies=[require("attendance.read")])
def corrections(db: Db, ctx: Member, status: str = "pending") -> list[dict[str, Any]]:
    query = (select(AttendanceCorrection, AttendanceRecord.date, Student.full_name, AttendanceSession.section_id, User.full_name.label("by"))
             .join(AttendanceRecord, AttendanceRecord.id == AttendanceCorrection.record_id).join(Student, Student.id == AttendanceRecord.student_id)
             .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id).outerjoin(User, User.id == AttendanceCorrection.requested_by)
             .where(AttendanceCorrection.status == status).order_by(AttendanceCorrection.created_at.desc()).limit(200))
    if not ctx.can("attendance.approve"):
        query = query.where(AttendanceCorrection.requested_by == ctx.user_id)
    names = academics.section_names(db)
    return [row_dict(c) | {"date": day, "student": student, "section": names.get(section), "requested_by_name": by,
                           "own": c.requested_by == ctx.user_id} for c, day, student, section, by in db.execute(query)]


@router.post("/corrections", status_code=201, dependencies=[require("attendance.mark")])
def ask_correction(body: Correction, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.request_correction(db, ctx, body.record_id, body.new_status, body.reason))


@router.post("/corrections/{correction_id}/decide", dependencies=[require("attendance.approve")])
def decide(correction_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.decide_correction(db, ctx, correction_id, body.approve))


@router.get("/leave", dependencies=[require("attendance.read")])
def leave_requests(db: Db, ctx: Member, status: str = "pending") -> list[dict[str, Any]]:
    names = academics.section_names(db)
    year = academics.current_year(db)
    rows = db.execute(select(StudentLeave, Student.full_name, Enrolment.section_id).join(Student, Student.id == StudentLeave.student_id)
                      .outerjoin(Enrolment, (Enrolment.student_id == Student.id) & (Enrolment.academic_year_id == year.id))
                      .where(StudentLeave.status == status, academics.visible_student_filter(db, ctx)).order_by(StudentLeave.from_date.desc()).limit(200))
    return [row_dict(leave) | {"student": name, "section": names.get(section)} for leave, name, section in rows]


@router.post("/leave/{leave_id}/decide", dependencies=[require("attendance.mark", "attendance.approve")])
def decide_leave(leave_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.decide_leave(db, ctx, leave_id, body.approve, body.note))
