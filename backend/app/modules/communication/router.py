import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from app.core import cache
from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import page_body, row_dict
from app.core.db import Session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics.models import TeachingAssignment
from app.modules.academics.service import assigned_sections, current_year, need_student, section_names
from app.modules.communication import announcements, complaints
from app.modules.communication.models import (
    Announcement,
    Complaint,
    ComplaintUpdate,
    Conversation,
    Delivery,
    MeetingDay,
    MeetingSlot,
    Message,
    Notification,
    NotificationPreference,
)
from app.modules.communication.service import KINDS, enabled_channels, notify
from app.modules.identity.models import User
from app.modules.people.models import Employee, Enrolment, Guardian, Student, StudentGuardian

router = APIRouter()
ZONE = ZoneInfo("Asia/Kolkata")
Channel = Literal["email", "sms", "whatsapp", "push"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Audience(Body):
    audience: Annotated[list[Literal["parents", "students", "staff"]], Field(max_length=3)]
    class_ids: list[uuid.UUID] = []
    section_ids: list[uuid.UUID] = []


class AnnouncementBody(Body):
    title: Annotated[str, Field(min_length=3, max_length=200)]
    body: Annotated[str, Field(min_length=3, max_length=20_000)]
    category: Literal["circular", "notice", "homework", "emergency", "event"] = "circular"
    audience: Audience
    channels: list[Channel] = ["email"]
    publish_at: datetime | None = None


class Decision(Body):
    approve: bool
    note: Annotated[str, Field(max_length=300)] = ""


class Preference(Body):
    kind: str
    channels: list[Channel]


class NewMessage(Body):
    body: Annotated[str, Field(min_length=1, max_length=5000)]


class StartConversation(NewMessage):
    student_id: uuid.UUID
    guardian_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None


class ComplaintBody(Body):
    category: Literal["academic", "fees", "transport", "hostel", "safety", "facilities", "staff", "other"] = "other"
    subject: Annotated[str, Field(min_length=3, max_length=200)]
    body: Annotated[str, Field(min_length=5, max_length=10_000)]
    student_id: uuid.UUID | None = None


class ComplaintChange(Body):
    assigned_to: uuid.UUID | None = None
    status: Literal["in_progress", "resolved", "closed"] | None = None
    due_on: date | None = None
    resolution: Annotated[str, Field(max_length=5000)] | None = None
    note: Annotated[str, Field(max_length=5000)] = ""
    is_internal: bool = False


class MeetingBody(Body):
    title: Annotated[str, Field(min_length=3, max_length=160)]
    held_on: date
    venue: Annotated[str, Field(max_length=160)] = ""
    class_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=40)]
    starts_at: time
    ends_at: time
    minutes: Annotated[int, Field(ge=5, le=60)] = 10


class SlotNote(Body):
    summary: Annotated[str, Field(max_length=600)]


# Notifications ---------------------------------------------------------------------------------------------

@router.get("/notifications", tags=["Notifications"])
def notifications(db: Db, ctx: Member, unread: bool = False, page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 20) -> dict[str, Any]:
    query = select(Notification).where(Notification.user_id == ctx.user_id)
    if unread:
        query = query.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Notification.created_at.desc()).limit(page_size).offset((page - 1) * page_size))
    waiting = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == ctx.user_id, Notification.read_at.is_(None)))
    return page_body([row_dict(n) for n in rows], total, page, page_size) | {"unread": waiting}


@router.post("/notifications/read", tags=["Notifications"], status_code=204)
def mark_read(db: Db, ctx: Member, notification_id: uuid.UUID | None = None) -> None:
    query = update(Notification).where(Notification.user_id == ctx.user_id, Notification.read_at.is_(None))
    db.execute((query.where(Notification.id == notification_id) if notification_id else query).values(read_at=datetime.now(UTC)))


@router.get("/notifications/preferences", tags=["Notifications"])
def preferences(db: Db, ctx: Member) -> dict[str, Any]:
    chosen = dict(db.execute(select(NotificationPreference.kind, NotificationPreference.channels).where(NotificationPreference.user_id == ctx.user_id)).tuples().all())
    return {"available": sorted(enabled_channels(db)), "kinds": [{"kind": k, "label": label, "channels": chosen.get(k, list(default))} for k, (label, default) in KINDS.items()]}


@router.put("/notifications/preferences", tags=["Notifications"], status_code=204)
def set_preference(body: Preference, db: Db, ctx: Member) -> None:
    if body.kind not in KINDS:
        raise invalid("Unknown kind of notification.", kind="Not valid.")
    row = db.scalars(select(NotificationPreference).where(NotificationPreference.user_id == ctx.user_id, NotificationPreference.kind == body.kind)).first() or NotificationPreference(user_id=ctx.user_id, kind=body.kind)
    row.channels = sorted(set(body.channels))
    db.add(row)


@router.get("/deliveries", tags=["Notifications"], dependencies=[require("communication.approve", "school.write")])
def deliveries(db: Db, status: str = "", channel: str = "", page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 50) -> dict[str, Any]:
    query = select(Delivery)
    if status:
        query = query.where(Delivery.status == status)
    if channel:
        query = query.where(Delivery.channel == channel)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    counts = [{"channel": c, "status": s, "count": n} for c, s, n in db.execute(select(Delivery.channel, Delivery.status, func.count()).group_by(Delivery.channel, Delivery.status))]
    rows = db.scalars(query.order_by(Delivery.created_at.desc()).limit(page_size).offset((page - 1) * page_size))
    return page_body([row_dict(d, ("tenant_id", "body")) for d in rows], total, page, page_size) | {"counts": counts}


@router.get("/notices", tags=["Notifications"])
def notices(db: Db, ctx: Member) -> list[dict[str, Any]]:
    """The circulars this person received, newest first, with their full text and files."""
    from app.modules.tenancy.files import attachments

    received: dict[uuid.UUID, dict[str, Any]] = {}
    for row, notification_id, read_at in db.execute(select(Announcement, Notification.id, Notification.read_at).join(Notification, Notification.announcement_id == Announcement.id)
                                                    .where(Notification.user_id == ctx.user_id, Announcement.status == "published").order_by(Announcement.published_at.desc()).limit(200)):
        received.setdefault(row.id, {"id": row.id, "title": row.title, "body": row.body, "category": row.category, "published_at": row.published_at, "notification_id": notification_id, "read": read_at is not None})
    files = attachments(db, "announcements", received)
    return [notice | {"files": files.get(key, [])} for key, notice in received.items()]


# Circulars -------------------------------------------------------------------------------------------------

@router.get("/announcements", tags=["Circulars"], dependencies=[require("communication.read")])
def list_announcements(db: Db, ctx: Member, status: str = "") -> list[dict[str, Any]]:
    query = select(Announcement, User.full_name).outerjoin(User, User.id == Announcement.author_id)
    if not ctx.can("communication.approve"):
        query = query.where((Announcement.author_id == ctx.user_id) | ((Announcement.status == "published") & Announcement.audience["audience"].contains(["staff"])))
    if status:
        query = query.where(Announcement.status == status)
    reads = dict(db.execute(select(Notification.announcement_id, func.count()).where(Notification.announcement_id.is_not(None), Notification.read_at.is_not(None)).group_by(Notification.announcement_id)).tuples().all())
    return [row_dict(a) | {"author": name, "own": a.author_id == ctx.user_id, "read": reads.get(a.id, 0)} for a, name in db.execute(query.order_by(func.coalesce(Announcement.published_at, Announcement.created_at).desc()).limit(200))]


@router.post("/announcements", tags=["Circulars"], status_code=201, dependencies=[require("communication.send")])
def create_announcement(body: AnnouncementBody, db: Db, ctx: Member) -> dict[str, Any]:
    values = body.model_dump() | {"audience": body.audience.model_dump(mode="json")}
    announcements.check(db, ctx, values)
    row = Announcement(author_id=ctx.user_id, **values)
    db.add(row)
    db.flush()
    audit(db, ctx, "communication.create", "announcements", row.id, summary=f"Wrote “{row.title}”")
    return row_dict(row)


def _own_draft(db: Session, ctx: Ctx, announcement_id: uuid.UUID) -> Announcement:
    row = db.scalars(select(Announcement).where(Announcement.id == announcement_id).with_for_update()).first()
    if row is None or (row.author_id != ctx.user_id and not ctx.can("communication.approve")):
        raise not_found("Circular")
    if row.status not in ("draft", "returned"):
        raise conflict("Only a draft can be changed.")
    return row


@router.put("/announcements/{announcement_id}", tags=["Circulars"], dependencies=[require("communication.send")])
def update_announcement(announcement_id: uuid.UUID, body: AnnouncementBody, db: Db, ctx: Member) -> dict[str, Any]:
    row, values = _own_draft(db, ctx, announcement_id), body.model_dump() | {"audience": body.audience.model_dump(mode="json")}
    announcements.check(db, ctx, values)
    for name, value in values.items():
        setattr(row, name, value)
    db.flush()
    return row_dict(row)


@router.post("/announcements/{announcement_id}/submit", tags=["Circulars"], dependencies=[require("communication.send")])
def submit_announcement(announcement_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(announcements.submit(db, ctx, _own_draft(db, ctx, announcement_id)))


@router.post("/announcements/{announcement_id}/decide", tags=["Circulars"], dependencies=[require("communication.approve")])
def decide_announcement(announcement_id: uuid.UUID, body: Decision, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(announcements.decide(db, ctx, announcement_id, body.approve, body.note))


@router.delete("/announcements/{announcement_id}", tags=["Circulars"], status_code=204, dependencies=[require("communication.send")])
def delete_announcement(announcement_id: uuid.UUID, db: Db, ctx: Member) -> None:
    db.delete(_own_draft(db, ctx, announcement_id))


# Messages between families and staff -----------------------------------------------------------------------

def _side(ctx: Ctx) -> str:
    if ctx.guardian_id and ctx.scope == "family":
        return "guardian"
    if ctx.employee_id and ctx.can("messages.use"):
        return "employee"
    raise forbidden("Messages are for parents and teachers.")


def _conversation(db: Session, ctx: Ctx, conversation_id: uuid.UUID) -> tuple[Conversation, str]:
    side, row = _side(ctx), db.get(Conversation, conversation_id)
    if row is None or (row.guardian_id if side == "guardian" else row.employee_id) != (ctx.guardian_id if side == "guardian" else ctx.employee_id):
        raise not_found("Conversation")
    # A guardian who has been unlinked from the child loses the conversation at once.
    if side == "guardian" and db.scalar(select(StudentGuardian.id).where(StudentGuardian.guardian_id == row.guardian_id, StudentGuardian.student_id == row.student_id)) is None:
        raise not_found("Conversation")
    return row, side


@router.get("/conversations", tags=["Messages"])
def conversations(db: Db, ctx: Member) -> list[dict[str, Any]]:
    side = _side(ctx)
    column, own = (Conversation.guardian_id, ctx.guardian_id) if side == "guardian" else (Conversation.employee_id, ctx.employee_id)
    last = select(Message.conversation_id, func.max(Message.created_at).label("at")).group_by(Message.conversation_id).subquery()
    preview = {m.conversation_id: m for m in db.scalars(select(Message).join(last, (last.c.conversation_id == Message.conversation_id) & (last.c.at == Message.created_at)))}
    rows = db.execute(select(Conversation, Student.full_name, Guardian.full_name.label("guardian"), Employee.full_name.label("teacher")).join(Student, Student.id == Conversation.student_id).join(Guardian, Guardian.id == Conversation.guardian_id)
                      .join(Employee, Employee.id == Conversation.employee_id).where(column == own).order_by(Conversation.last_message_at.desc().nulls_last()))
    result = []
    for row, student, guardian, teacher in rows:
        seen, message = (row.guardian_read_at if side == "guardian" else row.employee_read_at), preview.get(row.id)
        result.append({"id": row.id, "student": student, "student_id": row.student_id, "with": teacher if side == "guardian" else guardian, "last_message_at": row.last_message_at, "preview": message.body[:120] if message else "",
                       "unread": bool(message and message.author_id != ctx.user_id and (seen is None or message.created_at > seen))})
    return result


@router.get("/conversations/contacts", tags=["Messages"])
def contacts(db: Db, ctx: Member) -> list[dict[str, Any]]:
    """For parents, the teachers of their children. For staff, guardians of students they teach."""
    from app.modules.academics.models import Section, Subject
    from app.modules.portal.service import own_student_ids

    year = current_year(db)
    if _side(ctx) == "guardian":
        result: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}
        for student_id, student, section_id, teacher_id in db.execute(select(Student.id, Student.full_name, Enrolment.section_id, Section.class_teacher_id).join(Enrolment, Enrolment.student_id == Student.id).join(Section, Section.id == Enrolment.section_id)
                                                                      .where(Student.id.in_(own_student_ids(db, ctx)), Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled")):
            people = {e: [s] for e, s in ((teacher_id, "Class teacher"),) if e}
            for employee_id, subject in db.execute(select(TeachingAssignment.employee_id, Subject.name).join(Subject, Subject.id == TeachingAssignment.subject_id).where(TeachingAssignment.section_id == section_id, TeachingAssignment.academic_year_id == year.id)):
                people.setdefault(employee_id, []).append(subject)
            names = dict(db.execute(select(Employee.id, Employee.full_name).where(Employee.id.in_(people), Employee.status == "active")).tuples().all())
            result |= {(student_id, e): {"student_id": student_id, "student": student, "employee_id": e, "name": names[e], "detail": ", ".join(d)} for e, d in people.items() if e in names}
        return sorted(result.values(), key=lambda c: (c["student"], c["name"]))
    names, sections = section_names(db), assigned_sections(db, ctx.employee_id)
    query = select(Student.id, Student.full_name, Enrolment.section_id, Guardian.id.label("guardian_id"), Guardian.full_name.label("guardian"), StudentGuardian.relation).join(Enrolment, Enrolment.student_id == Student.id)\
        .join(StudentGuardian, StudentGuardian.student_id == Student.id).join(Guardian, Guardian.id == StudentGuardian.guardian_id).where(Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled", Guardian.user_id.is_not(None))
    if ctx.scope != "school":
        query = query.where(Enrolment.section_id.in_(sections))
    return [{"student_id": r.id, "student": r.full_name, "guardian_id": r.guardian_id, "name": r.guardian, "detail": f"{r.relation.capitalize()} of {r.full_name}, {names.get(r.section_id)}"} for r in db.execute(query.order_by(Student.full_name).limit(500))]


def _post(db: Session, ctx: Ctx, row: Conversation, side: str, body: str) -> Message:
    cache.limit("message", str(ctx.user_id), 60, 600)
    now = datetime.now(UTC)
    message = Message(conversation_id=row.id, author_id=ctx.user_id, author_name=ctx.name, from_staff=side == "employee", body=body)
    row.last_message_at = now
    setattr(row, f"{side}_read_at", now)
    db.add(message)
    db.flush()
    target = db.scalar(select(Employee.user_id).where(Employee.id == row.employee_id)) if side == "guardian" else db.scalar(select(Guardian.user_id).where(Guardian.id == row.guardian_id))
    # The message itself is not copied into email, because it is about a child.
    notify(db, [target], "message", f"New message from {ctx.name}", "Sign in to read and reply.", "/app/messages" if side == "guardian" else "/family/messages", student_id=row.student_id)
    return message


@router.post("/conversations", tags=["Messages"], status_code=201)
def start_conversation(body: StartConversation, db: Db, ctx: Member) -> dict[str, Any]:
    side = _side(ctx)
    allowed = contacts(db, ctx)
    guardian_id, employee_id = (ctx.guardian_id, body.employee_id) if side == "guardian" else (body.guardian_id, ctx.employee_id)
    if not any(c["student_id"] == body.student_id and c.get("employee_id" if side == "guardian" else "guardian_id") == (employee_id if side == "guardian" else guardian_id) for c in allowed):
        raise forbidden("You can't start a conversation with this person.")
    row = db.scalars(select(Conversation).where(Conversation.student_id == body.student_id, Conversation.guardian_id == guardian_id, Conversation.employee_id == employee_id)).first()
    if row is None:
        row = Conversation(student_id=body.student_id, guardian_id=guardian_id, employee_id=employee_id)
        db.add(row)
        db.flush()
    _post(db, ctx, row, side, body.body)
    return {"id": row.id}


@router.get("/conversations/{conversation_id}", tags=["Messages"])
def read_conversation(conversation_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    row, side = _conversation(db, ctx, conversation_id)
    setattr(row, f"{side}_read_at", datetime.now(UTC))
    messages = db.scalars(select(Message).where(Message.conversation_id == row.id).order_by(Message.created_at.desc()).limit(200))
    return {"id": row.id, "student": db.get_one(Student, row.student_id).full_name, "with": (db.get_one(Employee, row.employee_id) if side == "guardian" else db.get_one(Guardian, row.guardian_id)).full_name,
            "messages": [row_dict(m) | {"own": m.author_id == ctx.user_id} for m in reversed(list(messages))]}


@router.post("/conversations/{conversation_id}/messages", tags=["Messages"], status_code=201)
def send_message(conversation_id: uuid.UUID, body: NewMessage, db: Db, ctx: Member) -> dict[str, Any]:
    row, side = _conversation(db, ctx, conversation_id)
    return row_dict(_post(db, ctx, row, side, body.body)) | {"own": True}


# Complaints ------------------------------------------------------------------------------------------------

@router.get("/complaints", tags=["Complaints"], dependencies=[require("complaints.read")])
def list_complaints(db: Db, ctx: Member, status: str = "") -> list[dict[str, Any]]:
    query = select(Complaint, Employee.full_name, Student.full_name.label("student")).outerjoin(Employee, Employee.id == Complaint.assigned_to).outerjoin(Student, Student.id == Complaint.student_id)
    if status:
        query = query.where(Complaint.status.in_(status.split(",")))
    today = date.today()
    return [row_dict(c) | {"owner": owner, "student": student, "is_overdue": bool(c.status in ("open", "in_progress") and c.due_on and c.due_on < today)} for c, owner, student in db.execute(query.order_by(Complaint.due_on.nulls_last(), Complaint.created_at.desc()).limit(300))]


@router.post("/complaints", tags=["Complaints"], status_code=201, dependencies=[require("complaints.write")])
def create_complaint(body: ComplaintBody, db: Db, ctx: Member) -> dict[str, Any]:
    if body.student_id:
        need_student(db, ctx, body.student_id)
    return row_dict(complaints.raise_complaint(db, ctx, body.model_dump()))


def complaint_detail(db: Session, row: Complaint, staff: bool) -> dict[str, Any]:
    query = select(ComplaintUpdate).where(ComplaintUpdate.complaint_id == row.id)
    owner = db.scalar(select(Employee.full_name).where(Employee.id == row.assigned_to)) if row.assigned_to else None
    student = db.scalar(select(Student.full_name).where(Student.id == row.student_id)) if row.student_id else None
    return row_dict(row) | {"owner": owner, "student": student, "updates": [row_dict(u) for u in db.scalars((query if staff else query.where(ComplaintUpdate.is_internal.is_(False))).order_by(ComplaintUpdate.created_at))]}


@router.get("/complaints/{complaint_id}", tags=["Complaints"], dependencies=[require("complaints.read")])
def read_complaint(complaint_id: uuid.UUID, db: Db) -> dict[str, Any]:
    row = db.get(Complaint, complaint_id)
    if row is None:
        raise not_found("Complaint")
    return complaint_detail(db, row, staff=True)


@router.patch("/complaints/{complaint_id}", tags=["Complaints"], dependencies=[require("complaints.write")])
def update_complaint(complaint_id: uuid.UUID, body: ComplaintChange, db: Db, ctx: Member) -> dict[str, Any]:
    values = body.model_dump(exclude={"note", "is_internal"}, exclude_none=True)
    return complaint_detail(db, complaints.update(db, ctx, complaint_id, values, body.note, body.is_internal), staff=True)


# Parent-teacher meetings -----------------------------------------------------------------------------------

@router.get("/meetings", tags=["Meetings"], dependencies=[require("communication.read")])
def meetings(db: Db) -> list[dict[str, Any]]:
    counts = {m: (total, booked) for m, total, booked in db.execute(select(MeetingSlot.meeting_id, func.count(), func.count(MeetingSlot.student_id)).group_by(MeetingSlot.meeting_id))}
    return [row_dict(m) | {"slots": counts.get(m.id, (0, 0))[0], "booked": counts.get(m.id, (0, 0))[1]} for m in db.scalars(select(MeetingDay).order_by(MeetingDay.held_on.desc()).limit(50))]


@router.post("/meetings", tags=["Meetings"], status_code=201, dependencies=[require("communication.send")])
def create_meeting(body: MeetingBody, db: Db, ctx: Member) -> dict[str, Any]:
    """Creates back-to-back slots for every teacher of the chosen classes."""
    from app.modules.academics.models import Section
    from app.modules.communication.service import notify_families

    if ctx.scope != "school":
        raise forbidden("The school office sets up meeting days.")
    if body.held_on < date.today() or body.ends_at <= body.starts_at:
        raise invalid("Check the date and times.", held_on="Choose a coming date.", ends_at="Must be after the start.")
    year = current_year(db)
    sections = list(db.scalars(select(Section.id).where(Section.class_id.in_(body.class_ids))))
    teachers = set(db.scalars(select(TeachingAssignment.employee_id).where(TeachingAssignment.section_id.in_(sections), TeachingAssignment.academic_year_id == year.id)))
    if not teachers:
        raise conflict("No teachers are assigned to these classes yet.")
    meeting = MeetingDay(title=body.title, held_on=body.held_on, venue=body.venue, class_ids=[str(c) for c in body.class_ids])
    db.add(meeting)
    db.flush()
    start, end = (datetime.combine(body.held_on, t, ZONE) for t in (body.starts_at, body.ends_at))
    starts = [start + timedelta(minutes=body.minutes * n) for n in range(int((end - start).total_seconds() // 60) // body.minutes)]
    db.add_all(MeetingSlot(meeting_id=meeting.id, employee_id=t, starts_at=s, minutes=body.minutes) for t in teachers for s in starts)
    db.flush()
    students = db.scalars(select(Enrolment.student_id).where(Enrolment.section_id.in_(sections), Enrolment.academic_year_id == year.id, Enrolment.status == "enrolled"))
    notify_families(db, students, "meeting", f"{meeting.title} on {meeting.held_on:%d %B}", "Choose a time with each teacher.", "/family/meetings")
    audit(db, ctx, "meetings.create", "meeting_days", meeting.id, summary=f"Created {meeting.title} with {len(teachers) * len(starts)} slots")
    return row_dict(meeting) | {"slots": len(teachers) * len(starts)}


@router.get("/meetings/{meeting_id}/slots", tags=["Meetings"], dependencies=[require("communication.read")])
def slots(meeting_id: uuid.UUID, db: Db, ctx: Member, mine: bool = False) -> list[dict[str, Any]]:
    query = select(MeetingSlot, Employee.full_name, Student.full_name.label("student"), Guardian.full_name.label("guardian")).join(Employee, Employee.id == MeetingSlot.employee_id).outerjoin(Student, Student.id == MeetingSlot.student_id)\
        .outerjoin(Guardian, Guardian.id == MeetingSlot.guardian_id).where(MeetingSlot.meeting_id == meeting_id)
    if mine or ctx.scope != "school":
        query = query.where(MeetingSlot.employee_id == ctx.employee_id)
    return [row_dict(s) | {"teacher": t, "student": st, "guardian": g} for s, t, st, g in db.execute(query.order_by(Employee.full_name, MeetingSlot.starts_at))]


@router.patch("/meeting-slots/{slot_id}", tags=["Meetings"])
def write_summary(slot_id: uuid.UUID, body: SlotNote, db: Db, ctx: Member) -> dict[str, Any]:
    row = db.get(MeetingSlot, slot_id)
    if row is None or row.employee_id != ctx.employee_id:
        raise not_found("Meeting")
    row.summary = body.summary
    db.flush()
    return row_dict(row)
