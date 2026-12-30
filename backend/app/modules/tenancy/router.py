import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Header, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, literal, or_, select

from app.core import cache, storage
from app.core.audit import audit, changes_of
from app.core.context import Db, Member, require
from app.core.crud import LABEL_SEARCH, LABELS, LOOKUP_PERMISSION, Resource, describe, describe_resources, register, row_dict
from app.core.db import after_commit, tenant_session
from app.core.errors import AppError, conflict, forbidden, invalid, not_found
from app.core.security import check_link, sign_link
from app.modules.tenancy import files as rules
from app.modules.tenancy.models import BackgroundJob, Campus, EntityFile, FileObject, Tenant

router = APIRouter()
describe(Campus, lambda t: t.name, ("name",))


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# School profile and settings -------------------------------------------------------------------------------

class SchoolBody(Body):
    name: Annotated[str, Field(min_length=2, max_length=160)] | None = None
    email: EmailStr | None = None
    phone: Annotated[str, Field(max_length=20)] | None = None
    website: Annotated[str, Field(max_length=200, pattern=r"^(https?://.+)?$")] | None = None
    address: Annotated[str, Field(max_length=300)] | None = None
    city: Annotated[str, Field(max_length=80)] | None = None
    state: Annotated[str, Field(max_length=80)] | None = None
    pincode: Annotated[str, Field(pattern=r"^(\d{6})?$")] | None = None
    principal_name: Annotated[str, Field(max_length=160)] | None = None
    affiliation_no: Annotated[str, Field(max_length=40)] | None = None
    udise_code: Annotated[str, Field(pattern=r"^(\d{11})?$")] | None = None
    brand_color: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] | None = None
    logo_file_id: uuid.UUID | None = None


class LateFee(Body):
    enabled: bool = False
    grace_days: Annotated[int, Field(ge=0, le=90)] = 7
    method: Literal["fixed", "per_day", "percent"] = "fixed"
    amount_paise: Annotated[int, Field(ge=0, le=10_000_000)] = 10_000
    percent: Annotated[int, Field(ge=0, le=50)] = 0
    cap_paise: Annotated[int, Field(ge=0, le=10_000_000)] = 100_000


class LibraryRules(Body):
    student_days: Annotated[int, Field(ge=1, le=120)] = 14
    staff_days: Annotated[int, Field(ge=1, le=365)] = 30
    student_limit: Annotated[int, Field(ge=1, le=20)] = 2
    staff_limit: Annotated[int, Field(ge=1, le=50)] = 5
    renewals: Annotated[int, Field(ge=0, le=10)] = 2
    fine_per_day_paise: Annotated[int, Field(ge=0, le=100_000)] = 200


class SettingsBody(Body):
    channels: dict[Literal["email", "sms", "whatsapp", "push"], bool] | None = None
    late_fee: LateFee | None = None
    library: LibraryRules | None = None
    working_weekdays: Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)] | None = None
    attendance_edit_days: Annotated[int, Field(ge=0, le=30)] | None = None
    fee_reminder_days: Annotated[list[Annotated[int, Field(ge=-60, le=60)]], Field(max_length=8)] | None = None
    circulars_need_approval: bool | None = None


DEFAULTS: dict[str, Any] = {
    "channels": {"email": True, "sms": False, "whatsapp": False, "push": False}, "late_fee": LateFee().model_dump(),
    "library": LibraryRules().model_dump(), "working_weekdays": [0, 1, 2, 3, 4, 5], "attendance_edit_days": 2,
    "fee_reminder_days": [-5, 0, 7], "circulars_need_approval": True,
}


def school_settings(db: Any) -> dict[str, Any]:
    stored = db.scalar(select(Tenant.settings).where(Tenant.id == db.info["tenant_id"])) or {}
    return DEFAULTS | stored


@router.get("/school", tags=["School"])
def read_school(db: Db, ctx: Member) -> dict[str, Any]:
    tenant = db.get_one(Tenant, ctx.tenant)
    body = row_dict(tenant, ("notes", "settings", "onboarding"))
    return body | {"settings": school_settings(db) if ctx.can("school.read") else {}}


@router.patch("/school", tags=["School"], dependencies=[require("school.write")])
def update_school(body: SchoolBody, db: Db, ctx: Member) -> dict[str, Any]:
    values = body.model_dump(exclude_unset=True)
    tenant = db.scalars(select(Tenant).where(Tenant.id == ctx.tenant).with_for_update(of=Tenant, key_share=True)).one()
    if {"brand_color", "logo_file_id"} & {k for k, v in values.items() if v != getattr(tenant, k)} and "white_label" not in ctx.features:
        raise AppError(402, "upgrade_required", "School branding is part of the Professional plan.")
    if logo := values.get("logo_file_id"):
        file = db.get(FileObject, logo)
        if file is None or file.kind != "branding" or not file.mime.startswith("image/"):
            raise invalid("Upload the logo as an image first.", logo_file_id="Not an uploaded image.")
    for name, value in values.items():
        if value is None and name in ("name", "email"):
            raise invalid("Check the highlighted fields.", **{name: "This is required."})
        setattr(tenant, name, value if value is not None or name in ("logo_file_id", "phone", "website", "affiliation_no", "udise_code") else "")
    changed = changes_of(tenant)
    db.flush()
    if changed:
        audit(db, ctx, "school.update", "tenants", tenant.id, summary="Changed the school profile", changes=changed)
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))
    return row_dict(tenant, ("notes", "settings", "onboarding"))


@router.patch("/school/settings", tags=["School"], dependencies=[require("school.write")])
def update_settings(body: SettingsBody, db: Db, ctx: Member) -> dict[str, Any]:
    tenant = db.scalars(select(Tenant).where(Tenant.id == ctx.tenant).with_for_update(of=Tenant, key_share=True)).one()
    before, values = school_settings(db), body.model_dump(exclude_none=True)
    tenant.settings = {**tenant.settings, **values}
    audit(db, ctx, "school.settings", "tenants", tenant.id, summary=f"Changed settings: {', '.join(values)}",
          changes={k: [before.get(k), v] for k, v in values.items() if before.get(k) != v})
    db.flush()
    return school_settings(db)


# Descriptions, lookups and search --------------------------------------------------------------------------

@router.get("/meta/resources", tags=["Meta"])
def resources(ctx: Member) -> list[dict[str, Any]]:
    """Describes every register this person can open, so the app can draw its tables and forms."""
    return describe_resources(ctx)


# Shown beside the name, because two people can share one.
LOOKUP_DETAIL = {"students": "admission_no", "employees": "employee_no", "guardians": "phone", "books": "author", "items": "code"}


@router.get("/lookups/{table}", tags=["Meta"])
def lookup(table: str, db: Db, ctx: Member, q: str = "", ids: str = "", limit: Annotated[int, Query(ge=1, le=100)] = 30,
           parent: str = "", parent_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """Options for a dropdown."""
    from app.models import MODELS

    if ctx.scope == "family":
        raise forbidden()
    if table not in LABELS or (table in LOOKUP_PERMISSION and not ctx.can(LOOKUP_PERMISSION[table])):
        raise not_found("List")
    model = MODELS[table]
    label = LABELS[table](model)
    detail = LOOKUP_DETAIL.get(table)
    query = select(model.id, label.label("label"), (model.__table__.columns[detail] if detail else literal("")).label("detail"))
    if table == "students":
        from app.modules.academics.service import visible_student_filter

        query = query.where(visible_student_filter(db, ctx))
    if hasattr(model, "deleted_at"):
        query = query.where(model.deleted_at.is_(None))
    if parent and parent_id and parent in model.__table__.columns:
        query = query.where(model.__table__.columns[parent] == parent_id)
    if ids:
        wanted = [uuid.UUID(i) for i in ids.split(",")[:100] if re.fullmatch(r"[0-9a-fA-F-]{36}", i)]
        query = query.where(model.id.in_(wanted))
    elif q.strip():
        needle = f"%{q.strip()[:60]}%"
        query = query.where(or_(label.ilike(needle), *(model.__table__.columns[c].ilike(needle) for c in LABEL_SEARCH[table])))
    order = model.level if table == "classes" else (model.position if "position" in model.__table__.columns else label)
    rows = db.execute(query.order_by(order, label).limit(limit)).all()
    extra: dict[uuid.UUID, str] = {}
    if table == "students":
        from app.modules.academics.service import section_names
        from app.modules.people.models import Enrolment

        sections = dict(db.execute(select(Enrolment.student_id, Enrolment.section_id).where(Enrolment.student_id.in_([r.id for r in rows]), Enrolment.status == "enrolled")).tuples().all())
        names = section_names(db, sections.values())
        extra = {student: f"{names.get(section, '')}, " for student, section in sections.items()}
    return [{"id": r.id, "label": r.label, "detail": extra.get(r.id, "") + (r.detail or "")} for r in rows]


@router.get("/search", tags=["Meta"])
def search(q: Annotated[str, Query(min_length=2, max_length=80)], db: Db, ctx: Member) -> list[dict[str, Any]]:
    """Global search. Each kind of record appears only to people who may open it."""
    from app.modules.academics.service import section_names, visible_student_filter
    from app.modules.admissions.models import Application
    from app.modules.library.models import Book
    from app.modules.lms.models import Course
    from app.modules.people.models import Employee, Enrolment, Guardian, Student, StudentGuardian

    needle, found = f"%{q.strip()}%", []
    if ctx.can("students.read"):
        by_phone = select(StudentGuardian.student_id).join(Guardian, Guardian.id == StudentGuardian.guardian_id).where(
            or_(Guardian.phone.ilike(needle), Guardian.full_name.ilike(needle)))
        students = db.execute(select(Student.id, Student.full_name, Student.admission_no).where(
            Student.deleted_at.is_(None), visible_student_filter(db, ctx),
            or_(Student.full_name.ilike(needle), Student.admission_no.ilike(needle), Student.id.in_(by_phone)))
            .order_by(Student.full_name).limit(8)).all()
        sections = dict(db.execute(select(Enrolment.student_id, Enrolment.section_id).where(
            Enrolment.student_id.in_([s.id for s in students]), Enrolment.status == "enrolled")).tuples().all())
        names = section_names(db, sections.values())
        found += [{"kind": "Student", "id": s.id, "title": s.full_name, "detail": f"{names.get(sections.get(s.id), 'Not enrolled')}, {s.admission_no}",
                   "link": f"/app/students/{s.id}"} for s in students]
    if ctx.can("hr.read"):
        found += [{"kind": "Staff", "id": e.id, "title": e.full_name, "detail": e.employee_no, "link": f"/app/staff/{e.id}"} for e in db.execute(
            select(Employee.id, Employee.full_name, Employee.employee_no).where(Employee.deleted_at.is_(None), or_(
                Employee.full_name.ilike(needle), Employee.employee_no.ilike(needle), Employee.phone.ilike(needle))).limit(5))]
    if ctx.can("admissions.read"):
        found += [{"kind": "Application", "id": a.id, "title": a.child_name, "detail": a.number, "link": f"/app/admissions/{a.id}"} for a in db.execute(
            select(Application.id, Application.child_name, Application.number).where(or_(
                Application.child_name.ilike(needle), Application.number.ilike(needle), Application.phone.ilike(needle))).limit(5))]
    if ctx.can("library.read"):
        found += [{"kind": "Book", "id": b.id, "title": b.title, "detail": b.author, "link": f"/app/library?q={b.title}"} for b in db.execute(
            select(Book.id, Book.title, Book.author).where(or_(Book.title.ilike(needle), Book.author.ilike(needle), Book.isbn.ilike(needle))).limit(5))]
    if ctx.can("lms.read"):
        found += [{"kind": "Course", "id": c.id, "title": c.title, "detail": c.status.capitalize(), "link": f"/app/courses/{c.id}"} for c in db.execute(
            select(Course.id, Course.title, Course.status).where(Course.deleted_at.is_(None), Course.title.ilike(needle)).limit(5))]
    return found


# Files -----------------------------------------------------------------------------------------------------

STAFF_UPLOADS = {"branding": "school.write", "learning": "lms.author", "student": "documents.write", "staff": "hr.write",
                 "admission": "admissions.write", "notice": "communication.send", "finance": "finance.write", "exam": "exams.manage"}


@router.post("/files", tags=["Files"], status_code=201)
def upload(db: Db, ctx: Member, file: Annotated[UploadFile, File()], kind: Annotated[str, Form()]) -> dict[str, Any]:
    cache.limit("upload", str(ctx.user_id), 60, 600)
    if kind == "submission":
        if ctx.student_id is None:
            raise forbidden("Only students upload submissions.")
    elif kind not in STAFF_UPLOADS or not ctx.can(STAFF_UPLOADS[kind]):
        raise forbidden("You can't upload this kind of file.")
    stored = storage.store_upload(db, file, kind, ctx.user_id)
    audit(db, ctx, "file.upload", "files", stored.id, summary=f"Uploaded {stored.name}")
    return {"id": stored.id, "name": stored.name, "mime": stored.mime, "size": stored.size}


@router.get("/files/{file_id}/link", tags=["Files"])
def file_link(file_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, str]:
    """A five-minute link, because images, videos and PDF viewers can't send an Authorization header."""
    file = rules.readable(db, ctx, file_id)
    token = sign_link("file", f"{ctx.tenant}:{file.id}")
    return {"url": f"/api/v1/files/{ctx.tenant}/{file.id}/content?token={token}", "name": file.name, "mime": file.mime}


@router.get("/files/{school}/{file_id}/content", tags=["Files"], include_in_schema=False)
def file_content(school: uuid.UUID, file_id: uuid.UUID, token: str, range: Annotated[str | None, Header()] = None) -> StreamingResponse:
    if not check_link("file", f"{school}:{file_id}", token):
        raise AppError(410, "link_expired", "This file link has expired. Open the file again.")
    with tenant_session(school) as db:
        file = db.get(FileObject, file_id)
        if file is None:
            raise not_found("File")
        key, size, mime, name = file.key, file.size, file.mime, file.name
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", name)
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=300", "Content-Security-Policy": "sandbox; default-src 'none'",
               "Content-Disposition": f'{"inline" if mime in storage.INLINE else "attachment"}; filename="{ascii_name}"'}
    if mime == "application/pdf":
        headers.pop("Content-Security-Policy")  # browsers can't show a PDF inside a sandbox
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", range or "")
    if match and (match[1] or match[2]):
        start = int(match[1]) if match[1] else max(0, size - int(match[2]))
        end = min(int(match[2]), size - 1) if match[1] and match[2] else size - 1
        if start > end:
            raise AppError(416, "bad_range", "The requested part of the file does not exist.")
        headers |= {"Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(end - start + 1)}
        return StreamingResponse(storage.stream(key, start, end - start + 1), status_code=206, media_type=mime, headers=headers)
    return StreamingResponse(storage.stream(key), media_type=mime, headers=headers | {"Content-Length": str(size)})


class Attach(Body):
    entity: str
    entity_id: uuid.UUID
    file_id: uuid.UUID
    label: Annotated[str, Field(max_length=120)] = ""


class Verify(Body):
    status: Literal["verified", "rejected", "uploaded"]
    remarks: Annotated[str, Field(max_length=240)] = ""


def _need_entity(db: Any, ctx: Any, entity: str, entity_id: uuid.UUID, write: bool) -> None:
    from app.models import MODELS
    from app.modules.academics.service import need_student

    if entity not in rules.ATTACHABLE:
        raise not_found("Record type")
    ctx.need(rules.ATTACHABLE[entity][1 if write else 0])
    if entity == "students":
        need_student(db, ctx, entity_id)
    elif db.get(MODELS[entity], entity_id) is None:
        raise not_found()


@router.get("/attachments/{entity}/{entity_id}", tags=["Files"])
def list_attachments(entity: str, entity_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    _need_entity(db, ctx, entity, entity_id, write=False)
    return rules.attachments(db, entity, [entity_id]).get(entity_id, [])


@router.post("/attachments", tags=["Files"], status_code=201)
def add_attachment(body: Attach, db: Db, ctx: Member) -> dict[str, Any]:
    _need_entity(db, ctx, body.entity, body.entity_id, write=True)
    file = db.get(FileObject, body.file_id)
    if file is None or file.uploaded_by != ctx.user_id:
        raise invalid("Upload the file first.", file_id="Not found.")
    link = rules.attach(db, body.entity, body.entity_id, body.file_id, body.label)
    audit(db, ctx, "file.attach", body.entity, body.entity_id, summary=f"Attached {body.label or file.name}")
    return row_dict(link)


@router.patch("/attachments/{link_id}", tags=["Files"])
def verify_attachment(link_id: uuid.UUID, body: Verify, db: Db, ctx: Member) -> dict[str, Any]:
    link = db.get(EntityFile, link_id)
    if link is None:
        raise not_found("Attachment")
    _need_entity(db, ctx, link.entity, link.entity_id, write=True)
    if body.status == "rejected" and not body.remarks:
        raise invalid("Say why the document was rejected.", remarks="This is required.")
    link.status, link.remarks, link.verified_by = body.status, body.remarks, ctx.user_id
    audit(db, ctx, "file.verify", link.entity, link.entity_id, summary=f"Marked {link.label or 'a document'} as {body.status}")
    db.flush()
    return row_dict(link)


@router.delete("/attachments/{link_id}", tags=["Files"], status_code=204)
def remove_attachment(link_id: uuid.UUID, db: Db, ctx: Member) -> None:
    link = db.get(EntityFile, link_id)
    if link is None:
        raise not_found("Attachment")
    _need_entity(db, ctx, link.entity, link.entity_id, write=True)
    if link.entity == "submissions":
        raise conflict("A student's submitted work can't be removed.")
    file_id, entity, entity_id, label = link.file_id, link.entity, link.entity_id, link.label
    db.delete(link)
    db.flush()
    if not db.scalar(select(func.count(EntityFile.id)).where(EntityFile.file_id == file_id)):
        file = db.get_one(FileObject, file_id)
        key = file.key
        db.delete(file)
        after_commit(db, lambda: storage.remove(key))
    audit(db, ctx, "file.remove", entity, entity_id, summary=f"Removed {label or 'a document'}")


@router.get("/jobs/{job_id}", tags=["Meta"])
def job_status(job_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    job = db.get(BackgroundJob, job_id)
    if job is None or job.requested_by != ctx.user_id:
        raise not_found("Job")
    return row_dict(job, ("tenant_id", "params"))


def _campus_rules(db: Any, ctx: Any, obj: Campus, values: dict[str, Any]) -> None:
    if db.get(Campus, obj.id) is None and "multi_campus" not in ctx.features:
        raise AppError(402, "upgrade_required", "More than one campus is part of the Enterprise plan.")


register(router, Resource("campuses", Campus, "Campus", "/campuses", "academics.read", "school.write", plural="Campuses", order="-is_main,name",
                          columns=("name", "code", "address", "phone", "is_main"), readonly=("is_main",), before_save=_campus_rules,
                          actions=frozenset({"create", "update", "delete"})))
