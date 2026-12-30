import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core import cache
from app.core.context import Db, Member, client_ip, require
from app.core.crud import row_dict
from app.core.db import platform_session
from app.core.errors import conflict, invalid, not_found
from app.core.export import pdf_response
from app.modules.academics.service import current_year, need_section
from app.modules.documents import bulk, service
from app.modules.documents.models import Certificate
from app.modules.people.models import Employee, Student
from app.modules.tenancy.models import Tenant

router = APIRouter(tags=["Documents"])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Issue(Body):
    kind: Literal["transfer", "bonafide", "character", "participation", "course_completion", "experience"]
    student_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None
    details: Annotated[dict[Literal["reason", "purpose", "conduct", "event", "remarks"], Annotated[str, Field(max_length=300)]], Field(max_length=5)] = {}


class Reason(Body):
    reason: Annotated[str, Field(min_length=5, max_length=240)]


class Cards(Body):
    student_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=20)]


class SectionJob(Body):
    kind: Literal["report_cards", "id_cards"]
    section_id: uuid.UUID


@router.get("/certificates", dependencies=[require("documents.read")])
def certificates(db: Db, kind: str = "", student_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    query = select(Certificate, Student.full_name, Employee.full_name.label("staff")).outerjoin(Student, Student.id == Certificate.student_id).outerjoin(Employee, Employee.id == Certificate.employee_id)
    if kind:
        query = query.where(Certificate.kind == kind)
    if student_id:
        query = query.where(Certificate.student_id == student_id)
    return [row_dict(c, ("tenant_id", "data")) | {"name": student or staff, "title": service.KINDS[c.kind]} for c, student, staff in db.execute(query.order_by(Certificate.created_at.desc()).limit(300))]


@router.post("/certificates", status_code=201, dependencies=[require("documents.issue")])
def issue(body: Issue, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.issue(db, ctx, body.kind, body.student_id, body.employee_id, dict(body.details)))


@router.post("/certificates/{certificate_id}/revoke", dependencies=[require("documents.issue")])
def revoke(certificate_id: uuid.UUID, body: Reason, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.revoke(db, ctx, certificate_id, body.reason))


@router.get("/certificates/{certificate_id}/pdf", dependencies=[require("documents.read")])
def download(certificate_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    row = db.get(Certificate, certificate_id)
    if row is None:
        raise not_found("Certificate")
    if row.status == "revoked":
        raise conflict("This certificate was revoked and can't be printed.")
    return pdf_response(f"{service.KINDS[row.kind]} {row.number}", service.certificate_pdf(db, ctx.tenant, row))


@router.post("/id-cards", dependencies=[require("documents.issue")])
def id_cards(body: Cards, db: Db, ctx: Member) -> Response:
    rows = service.card_rows(db, None, body.student_ids)
    if not rows:
        raise invalid("Choose enrolled students.", student_ids="None of these students are enrolled.")
    return pdf_response("ID cards", service.id_cards(db, ctx.tenant, rows, current_year(db).ends_on))


@router.post("/document-jobs", status_code=202, dependencies=[require("documents.issue", "exams.manage")])
def start_job(body: SectionJob, db: Db, ctx: Member) -> dict[str, Any]:
    need_section(db, ctx, body.section_id)
    ctx.need("exams.read" if body.kind == "report_cards" else "documents.issue")
    return row_dict(bulk.start(db, ctx, body.kind, {"section_id": str(body.section_id)}), ("tenant_id", "params"))


@router.get("/public/verify/{code}", tags=["Public"])
def verify(code: str, request: Request) -> dict[str, Any]:
    """Confirms that a printed certificate is genuine, showing only what the paper itself shows."""
    cache.limit("verify", client_ip(request), 30, 600)
    with platform_session() as db:
        row = db.scalars(select(Certificate).where(Certificate.verify_code == code.lower()[:24])).first()
        if row is None:
            raise not_found("Certificate")
        return {"title": service.KINDS[row.kind], "number": row.number, "name": row.data.get("name"), "issued_on": row.issued_on, "status": row.status, "school": db.get_one(Tenant, row.tenant_id).name}
