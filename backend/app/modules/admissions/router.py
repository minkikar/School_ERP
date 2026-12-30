import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, or_, select

from app.core import cache
from app.core.audit import audit
from app.core.context import Ctx, Db, Member, client_ip, require
from app.core.crud import PHONE, Resource, describe, page_body, register, row_dict, with_labels
from app.core.db import Session, platform_session, tenant_session
from app.core.errors import conflict, forbidden, invalid, not_found
from app.core.security import digest, new_token
from app.core.sequence import next_number
from app.modules.academics.models import AcademicYear, SchoolClass
from app.modules.academics.service import current_year
from app.modules.admissions.models import Application, ApplicationEvent, Enquiry
from app.modules.communication.service import notify, queue_deliveries, users_with_permission
from app.modules.people import service as people
from app.modules.tenancy.files import attachments
from app.modules.tenancy.models import Tenant

router = APIRouter()
TAG = ["Admissions"]
describe(Enquiry, lambda t: t.child_name, ("child_name", "phone"), "admissions.read")
describe(Application, lambda t: t.child_name + " (" + t.number + ")", ("child_name", "number"), "admissions.read")

# Which status can follow which. Approval and rejection also need admissions.approve.
NEXT = {
    "submitted": {"under_review", "documents_pending", "rejected", "withdrawn"},
    "under_review": {"documents_pending", "assessment", "approved", "waitlisted", "rejected", "withdrawn"},
    "documents_pending": {"under_review", "rejected", "withdrawn"}, "assessment": {"approved", "waitlisted", "rejected", "withdrawn"},
    "waitlisted": {"approved", "rejected", "withdrawn"}, "approved": {"enrolled", "withdrawn"}, "rejected": {"under_review"}, "withdrawn": set(), "enrolled": set(),
}
DECISIONS = {"approved", "waitlisted", "rejected"}


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ApplicationBody(Body):
    class_id: uuid.UUID
    child_name: Annotated[str, Field(min_length=2, max_length=160)]
    gender: Literal["female", "male", "other"]
    date_of_birth: date
    guardian_name: Annotated[str, Field(min_length=2, max_length=160)]
    guardian_relation: Literal["mother", "father", "grandparent", "sibling", "guardian"] = "mother"
    phone: Annotated[str, Field(pattern=PHONE)]
    email: EmailStr | None = None
    address: Annotated[str, Field(max_length=300)] = ""
    city: Annotated[str, Field(max_length=80)] = ""
    previous_school: Annotated[str, Field(max_length=200)] = ""
    previous_class: Annotated[str, Field(max_length=40)] = ""
    is_rte: bool = False


class StaffApplication(ApplicationBody):
    academic_year_id: uuid.UUID | None = None
    enquiry_id: uuid.UUID | None = None
    fee_paise: Annotated[int, Field(ge=0, le=100_000_000)] = 0


class Move(Body):
    status: Literal["under_review", "documents_pending", "assessment", "approved", "waitlisted", "rejected", "withdrawn"]
    note: Annotated[str, Field(max_length=400)] = ""
    assessment_score: Annotated[Decimal, Field(ge=0, le=100)] | None = None


class Fee(Body):
    reference: Annotated[str, Field(min_length=1, max_length=80)]


class Enrol(Body):
    section_id: uuid.UUID
    admitted_on: date | None = None


def _submit(db: Session, data: dict[str, Any], actor: str) -> tuple[Application, str]:
    if db.get(SchoolClass, data["class_id"]) is None:
        raise invalid("Choose a class from the list.", class_id="Not found.")
    people.check_birth_date(data["date_of_birth"])
    data["academic_year_id"] = data.get("academic_year_id") or current_year(db).id
    if db.scalar(select(Application.id).where(Application.academic_year_id == data["academic_year_id"], Application.phone == data["phone"],
                                              func.lower(Application.child_name) == data["child_name"].lower(), Application.status.not_in(("withdrawn", "rejected")))):
        raise conflict("There is already an application for this child with this phone number.")
    token = new_token()
    application = Application(number=next_number(db, "application"), tracking_hash=digest(token), **data)
    db.add(application)
    db.flush()
    db.add(ApplicationEvent(application_id=application.id, to_status="submitted", actor=actor, note="Application received"))
    if application.enquiry_id and (enquiry := db.get(Enquiry, application.enquiry_id)):
        enquiry.stage = "applied"
    return application, token


def _tell_family(db: Session, application: Application, subject: str, body: str) -> None:
    if application.email:
        queue_deliveries(db, [{"channel": "email", "recipient": application.email, "subject": subject, "body": body}])


@router.get("/applications", tags=TAG, dependencies=[require("admissions.read")])
def applications(db: Db, q: str = "", status: str = "", class_id: uuid.UUID | None = None, year_id: uuid.UUID | None = None,
                 page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 25) -> dict[str, Any]:
    query = select(Application)
    if q.strip():
        needle = f"%{q.strip()}%"
        query = query.where(or_(Application.child_name.ilike(needle), Application.number.ilike(needle), Application.phone.ilike(needle), Application.guardian_name.ilike(needle)))
    if status:
        query = query.where(Application.status.in_(status.split(",")))
    if class_id:
        query = query.where(Application.class_id == class_id)
    if year_id:
        query = query.where(Application.academic_year_id == year_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Application.created_at.desc()).limit(page_size).offset((page - 1) * page_size))
    return page_body(with_labels(db, Application, [row_dict(r, ("tenant_id", "tracking_hash")) for r in rows]), total, page, page_size)


@router.get("/applications/summary", tags=TAG, dependencies=[require("admissions.read")])
def summary(db: Db) -> dict[str, Any]:
    year = current_year(db)
    stages = dict(db.execute(select(Application.status, func.count()).where(Application.academic_year_id == year.id).group_by(Application.status)).tuples().all())
    enquiries = dict(db.execute(select(Enquiry.stage, func.count()).group_by(Enquiry.stage)).tuples().all())
    sources = dict(db.execute(select(Enquiry.source, func.count()).group_by(Enquiry.source)).tuples().all())
    due = db.scalar(select(func.count(Enquiry.id)).where(Enquiry.follow_up_on <= date.today(), Enquiry.stage.in_(("new", "contacted", "visited"))))
    by_class = [{"class": name, "applications": count} for name, count in db.execute(
        select(SchoolClass.name, func.count(Application.id)).join(Application, Application.class_id == SchoolClass.id)
        .where(Application.academic_year_id == year.id).group_by(SchoolClass.id, SchoolClass.name, SchoolClass.level).order_by(SchoolClass.level))]
    return {"applications": stages, "enquiries": enquiries, "sources": sources, "follow_ups_due": due, "by_class": by_class}


@router.post("/applications", tags=TAG, status_code=201, dependencies=[require("admissions.write")])
def create(body: StaffApplication, db: Db, ctx: Member) -> dict[str, Any]:
    application, _ = _submit(db, body.model_dump(), ctx.name)
    audit(db, ctx, "admissions.create", "applications", application.id, summary=f"Application {application.number} for {application.child_name}")
    return row_dict(application, ("tenant_id", "tracking_hash"))


@router.get("/applications/{application_id}", tags=TAG, dependencies=[require("admissions.read")])
def read(application_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    application = db.get(Application, application_id)
    if application is None:
        raise not_found("Application")
    allowed = {s for s in NEXT[application.status] - {"enrolled"} if s not in DECISIONS or ctx.can("admissions.approve")}
    return with_labels(db, Application, [row_dict(application, ("tenant_id", "tracking_hash"))])[0] | {
        "events": [row_dict(e) for e in db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == application_id).order_by(ApplicationEvent.created_at))],
        "documents": attachments(db, "applications", [application_id]).get(application_id, []), "next": sorted(allowed),
        "can_enrol": application.status == "approved" and ctx.can("admissions.approve")}


@router.post("/applications/{application_id}/move", tags=TAG, dependencies=[require("admissions.write", "admissions.approve")])
def move(application_id: uuid.UUID, body: Move, db: Db, ctx: Member) -> dict[str, Any]:
    application = db.scalars(select(Application).where(Application.id == application_id).with_for_update()).first()
    if application is None:
        raise not_found("Application")
    if body.status not in NEXT[application.status]:
        raise conflict(f"An application that is {application.status.replace('_', ' ')} can't move to {body.status.replace('_', ' ')}.")
    if body.status in DECISIONS:
        ctx.need("admissions.approve")
        application.decided_by, application.decided_at, application.decision_note = ctx.user_id, datetime.now(UTC), body.note
    if body.status in ("rejected", "documents_pending") and not body.note:
        raise invalid("Add a note for the family.", note="This is required.")
    if body.assessment_score is not None:
        application.assessment_score = body.assessment_score
    before, application.status = application.status, body.status
    db.add(ApplicationEvent(application_id=application.id, from_status=before, to_status=body.status, note=body.note, actor=ctx.name))
    audit(db, ctx, "admissions.status", "applications", application.id, summary=f"{application.number}: {before} to {body.status}")
    _tell_family(db, application, f"Application {application.number}: {body.status.replace('_', ' ')}",
                 f"The application for {application.child_name} is now {body.status.replace('_', ' ')}.\n\n{body.note}")
    if body.status == "under_review":
        notify(db, users_with_permission(db, "admissions.approve"), "approval", f"Application to review: {application.child_name}", application.number, f"/app/admissions/{application.id}")
    db.flush()
    return row_dict(application, ("tenant_id", "tracking_hash"))


@router.post("/applications/{application_id}/fee", tags=TAG, dependencies=[require("admissions.write", "fees.collect")])
def record_fee(application_id: uuid.UUID, body: Fee, db: Db, ctx: Member) -> dict[str, Any]:
    application = db.scalars(select(Application).where(Application.id == application_id).with_for_update()).first()
    if application is None:
        raise not_found("Application")
    if application.fee_paid or application.fee_paise == 0:
        raise conflict("There is no application fee to collect.")
    application.fee_paid, application.fee_reference = True, body.reference
    db.add(ApplicationEvent(application_id=application.id, from_status=application.status, to_status=application.status, actor=ctx.name, note=f"Application fee received, {body.reference}"))
    audit(db, ctx, "admissions.fee", "applications", application.id, summary=f"Application fee received for {application.number}")
    return row_dict(application, ("tenant_id", "tracking_hash"))


@router.post("/applications/{application_id}/enrol", tags=TAG, status_code=201, dependencies=[require("admissions.approve")])
def enrol(application_id: uuid.UUID, body: Enrol, db: Db, ctx: Member) -> dict[str, Any]:
    """Turns an approved application into a student record, with the guardian and the section."""
    from app.modules.academics.models import Section
    from app.modules.fees.service import issue_for_new_student

    application = db.scalars(select(Application).where(Application.id == application_id).with_for_update()).first()
    if application is None:
        raise not_found("Application")
    if application.status != "approved":
        raise conflict("Approve the application before enrolling the student.")
    if application.fee_paise and not application.fee_paid:
        raise conflict("The application fee is still unpaid.")
    section = db.get(Section, body.section_id)
    if section is None or section.class_id != application.class_id:
        raise invalid("Choose a section of the class applied for.", section_id="Wrong class.")
    if db.scalar(select(AcademicYear.id).where(AcademicYear.id == application.academic_year_id, AcademicYear.is_current)) is None:
        raise forbidden("This application is for another academic year. Enrol the student once that year is current.")
    student = people.admit(db, ctx, {
        "full_name": application.child_name, "gender": application.gender, "date_of_birth": application.date_of_birth, "admitted_on": body.admitted_on,
        "address": application.address, "city": application.city, "previous_school": application.previous_school, "previous_class": application.previous_class,
        "is_rte": application.is_rte, "section_id": body.section_id,
        "guardians": [{"full_name": application.guardian_name, "phone": application.phone, "email": application.email, "relation": application.guardian_relation}]})
    application.status, application.student_id = "enrolled", student.id
    db.add(ApplicationEvent(application_id=application.id, from_status="approved", to_status="enrolled", actor=ctx.name, note=f"Admission number {student.admission_no}"))
    invoices = issue_for_new_student(db, ctx, student)
    _tell_family(db, application, "Admission confirmed", f"{student.full_name} has been admitted. The admission number is {student.admission_no}.")
    return {"student_id": student.id, "admission_no": student.admission_no, "invoices": invoices}


# Public form -----------------------------------------------------------------------------------------------

def _public_school(slug: str) -> uuid.UUID:
    with platform_session() as db:
        tenant = db.scalars(select(Tenant).where(Tenant.slug == slug, Tenant.status == "active")).first()
        if tenant is None:
            raise not_found("School")
        return tenant.id


@router.get("/public/admissions/{slug}", tags=["Public"])
def public_form(slug: str) -> dict[str, Any]:
    with tenant_session(_public_school(slug)) as db:
        tenant = db.scalars(select(Tenant)).one()
        year = current_year(db)
        return {"school": tenant.name, "city": tenant.city, "brand_color": tenant.brand_color, "year": year.name,
                "classes": [{"id": c.id, "name": c.name} for c in db.scalars(select(SchoolClass).order_by(SchoolClass.level))]}


@router.post("/public/admissions/{slug}", tags=["Public"], status_code=201)
def public_apply(slug: str, body: ApplicationBody, request: Request) -> dict[str, str]:
    cache.limit("public-application", client_ip(request), 5, 3600)
    with tenant_session(_public_school(slug)) as db:
        application, token = _submit(db, body.model_dump(), "Online form")
        audit(db, None, "admissions.create", "applications", application.id, summary=f"Online application {application.number}")
        notify(db, users_with_permission(db, "admissions.write"), "admission", f"New application: {application.child_name}", application.number, f"/app/admissions/{application.id}")
        _tell_family(db, application, f"Application {application.number} received",
                     f"We received the application for {application.child_name}. Keep this number and tracking code to check progress.\n\nNumber: {application.number}\nTracking code: {token}")
        return {"number": application.number, "tracking_code": token}


@router.get("/public/admissions/{slug}/track", tags=["Public"])
def track(slug: str, number: str, code: str, request: Request) -> dict[str, Any]:
    cache.limit("track-application", client_ip(request), 30, 900)
    with tenant_session(_public_school(slug)) as db:
        application = db.scalars(select(Application).where(Application.number == number.strip().upper(), Application.tracking_hash == digest(code.strip()))).first()
        if application is None:
            raise not_found("Application")
        events = db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == application.id).order_by(ApplicationEvent.created_at))
        return {"number": application.number, "child_name": application.child_name, "status": application.status,
                "events": [{"status": e.to_status, "note": e.note, "at": e.created_at} for e in events]}


def _enquiry_defaults(db: Session, ctx: Ctx, obj: Enquiry, values: dict[str, Any]) -> None:
    if obj.assigned_to is None and ctx.employee_id and "assigned_to" not in values:
        obj.assigned_to = ctx.employee_id


register(router, Resource("enquiries", Enquiry, "Enquiry", "/enquiries", "admissions.read", "admissions.write", plural="Enquiries", search=("child_name", "guardian_name", "phone"),
                          filters=("stage", "source"), before_save=_enquiry_defaults, columns=("child_name", "class_id", "guardian_name", "phone", "stage", "source", "follow_up_on")))
