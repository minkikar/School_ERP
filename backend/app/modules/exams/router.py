import uuid
from datetime import date, time
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Db, Member, require
from app.core.crud import describe, row_dict
from app.core.errors import conflict, not_found
from app.core.export import pdf_response, render_pdf, table_response
from app.modules.academics import service as academics
from app.modules.academics.models import SchoolClass, Subject
from app.modules.exams import service
from app.modules.exams.models import CoScholasticGrade, Exam, ExamPaper, ExamResult, PaperSection, ReportCard, Revaluation
from app.modules.people.models import Student
from app.modules.tenancy.models import Tenant

router = APIRouter(tags=["Examinations"])
Day = date  # a field called "date" would otherwise hide the type
describe(Exam, lambda t: t.name, ("name",), "exams.read")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ExamBody(Body):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    kind: Literal["unit_test", "periodic", "term", "pre_board", "annual"] = "term"
    weight: Annotated[Decimal, Field(ge=0, le=100)] = Decimal(100)
    instructions: Annotated[str, Field(max_length=1000)] = ""


class ClassesBody(Body):
    class_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=40)]
    # Set for a short test marked out of one number. Leave empty to use each class's board split.
    single_max: Annotated[Decimal, Field(gt=0, le=200)] | None = None


class PaperBody(Body):
    date: Day | None = None
    starts_at: time | None = None
    minutes: Annotated[int, Field(ge=10, le=600)] = 180
    room_id: uuid.UUID | None = None


class Status(Body):
    status: Literal["draft", "scheduled", "marks_entry", "review", "approved", "published"]


class MarkRow(Body):
    student_id: uuid.UUID
    marks: dict[str, str | float | None] = {}
    state: Literal["scored", "absent", "medical", "exempt"] = "scored"


class MarksBody(Body):
    rows: Annotated[list[MarkRow], Field(max_length=300)]
    submit: bool = False


class Review(Body):
    approve: bool
    remarks: Annotated[str, Field(max_length=300)] = ""


class RecheckBody(Body):
    accept: bool
    marks: dict[str, str | float | None] = {}
    response: Annotated[str, Field(min_length=3, max_length=400)]


class CoRow(Body):
    student_id: uuid.UUID
    area: str
    grade: str


class CoBody(Body):
    section_id: uuid.UUID
    term: Annotated[str, Field(max_length=40)] = "Annual"
    rows: Annotated[list[CoRow], Field(max_length=2000)]


class Remark(Body):
    remark: Annotated[str, Field(max_length=400)]


@router.get("/exams", dependencies=[require("exams.read")])
def exams(db: Db, year_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    year = academics.year_or_current(db, year_id)
    classes: dict[uuid.UUID, list[str]] = {}
    for exam_id, name in db.execute(select(ExamPaper.exam_id, SchoolClass.name).join(SchoolClass, SchoolClass.id == ExamPaper.class_id).group_by(ExamPaper.exam_id, SchoolClass.id, SchoolClass.name, SchoolClass.level).order_by(SchoolClass.level)):
        classes.setdefault(exam_id, []).append(name)
    progress: dict[uuid.UUID, dict[str, int]] = {}
    for exam_id, status, count in db.execute(select(ExamPaper.exam_id, PaperSection.status, func.count()).join(PaperSection, PaperSection.paper_id == ExamPaper.id).group_by(ExamPaper.exam_id, PaperSection.status)):
        progress.setdefault(exam_id, {})[status] = count
    return [row_dict(e) | {"classes": classes.get(e.id, []), "sheets": progress.get(e.id, {})} for e in db.scalars(select(Exam).where(Exam.academic_year_id == year.id).order_by(Exam.created_at.desc()))]


@router.post("/exams", status_code=201, dependencies=[require("exams.manage")])
def create_exam(body: ExamBody, db: Db, ctx: Member) -> dict[str, Any]:
    exam = Exam(academic_year_id=academics.current_year(db).id, **body.model_dump())
    db.add(exam)
    db.flush()
    audit(db, ctx, "exams.create", "exams", exam.id, summary=f"Created {exam.name}")
    return row_dict(exam)


@router.put("/exams/{exam_id}", dependencies=[require("exams.manage")])
def update_exam(exam_id: uuid.UUID, body: ExamBody, db: Db, ctx: Member) -> dict[str, Any]:
    exam = service.need_exam(db, exam_id, "draft", "scheduled", "marks_entry", lock=True)
    for name, value in body.model_dump().items():
        setattr(exam, name, value)
    audit(db, ctx, "exams.update", "exams", exam.id, summary=f"Changed {exam.name}")
    db.flush()
    return row_dict(exam)


@router.delete("/exams/{exam_id}", status_code=204, dependencies=[require("exams.manage")])
def delete_exam(exam_id: uuid.UUID, db: Db, ctx: Member) -> None:
    exam = service.need_exam(db, exam_id, "draft", lock=True)
    audit(db, ctx, "exams.delete", "exams", exam.id, summary=f"Deleted {exam.name}")
    db.delete(exam)


@router.get("/exams/{exam_id}", dependencies=[require("exams.read")])
def read_exam(exam_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    exam = service.need_exam(db, exam_id)
    papers = [row_dict(p) | {"class": c, "subject": s} for p, c, s in db.execute(select(ExamPaper, SchoolClass.name, Subject.name).join(SchoolClass, SchoolClass.id == ExamPaper.class_id)
              .join(Subject, Subject.id == ExamPaper.subject_id).where(ExamPaper.exam_id == exam_id).order_by(SchoolClass.level, ExamPaper.date.nulls_last(), Subject.name))]
    return row_dict(exam) | {"papers": papers, "sheets": service.my_sheets(db, ctx, exam_id)}


@router.post("/exams/{exam_id}/classes", dependencies=[require("exams.manage")])
def add_classes(exam_id: uuid.UUID, body: ClassesBody, db: Db, ctx: Member) -> dict[str, int]:
    exam = service.need_exam(db, exam_id, "draft", lock=True)
    added = sum(service.add_class(db, exam, c, body.single_max) for c in dict.fromkeys(body.class_ids))
    audit(db, ctx, "exams.classes", "exams", exam.id, summary=f"Added {added} papers to {exam.name}")
    return {"papers": added}


def _paper(db: Any, paper_id: uuid.UUID, *statuses: str) -> ExamPaper:
    paper = db.get(ExamPaper, paper_id)
    if paper is None:
        raise not_found("Paper")
    service.need_exam(db, paper.exam_id, *statuses)
    return paper


@router.patch("/exam-papers/{paper_id}", dependencies=[require("exams.manage")])
def schedule_paper(paper_id: uuid.UUID, body: PaperBody, db: Db, ctx: Member) -> dict[str, Any]:
    paper = service.schedule_paper(db, _paper(db, paper_id, "draft", "scheduled"), body.model_dump(exclude_unset=True))
    audit(db, ctx, "exams.schedule", "exam_papers", paper.id, summary="Changed a paper's schedule")
    return row_dict(paper)


@router.delete("/exam-papers/{paper_id}", status_code=204, dependencies=[require("exams.manage")])
def remove_paper(paper_id: uuid.UUID, db: Db, ctx: Member) -> None:
    paper = _paper(db, paper_id, "draft")
    audit(db, ctx, "exams.paper_remove", "exam_papers", paper.id, summary="Removed a paper")
    db.delete(paper)


@router.post("/exams/{exam_id}/status", dependencies=[require("exams.manage", "exams.publish")])
def change_status(exam_id: uuid.UUID, body: Status, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.move(db, ctx, service.need_exam(db, exam_id, lock=True), body.status))


@router.get("/mark-sheets", dependencies=[require("exams.read")])
def mark_sheets(db: Db, ctx: Member, exam_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    return service.my_sheets(db, ctx, exam_id)


@router.get("/mark-sheets/{sheet_id}", dependencies=[require("exams.read")])
def read_sheet(sheet_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return service.read_sheet(db, ctx, sheet_id)


@router.put("/mark-sheets/{sheet_id}", dependencies=[require("exams.marks", "exams.manage")])
def save_marks(sheet_id: uuid.UUID, body: MarksBody, db: Db, ctx: Member) -> dict[str, Any]:
    return service.save_marks(db, ctx, sheet_id, [r.model_dump() for r in body.rows], body.submit)


@router.post("/mark-sheets/{sheet_id}/review", dependencies=[require("exams.verify")])
def review_sheet(sheet_id: uuid.UUID, body: Review, db: Db, ctx: Member) -> dict[str, Any]:
    return service.review_sheet(db, ctx, sheet_id, body.approve, body.remarks)


def _results(db: Any, ctx: Any, exam: Exam, class_id: uuid.UUID | None, section_id: uuid.UUID | None) -> list[dict[str, Any]]:
    query = select(ExamResult, Student.full_name, Student.admission_no).join(Student, Student.id == ExamResult.student_id).where(ExamResult.exam_id == exam.id)
    allowed = academics.visible_sections(db, ctx)
    if allowed is not None:
        query = query.where(ExamResult.section_id.in_(allowed))
    if section_id:
        query = query.where(ExamResult.section_id == section_id)
    if class_id:
        query = query.where(ExamResult.class_id == class_id)
    names = academics.section_names(db)
    return [row_dict(r) | {"student": n, "admission_no": a, "section": names.get(r.section_id)} for r, n, a in db.execute(query.order_by(ExamResult.section_id, Student.full_name))]


@router.get("/exams/{exam_id}/results", dependencies=[require("exams.read")])
def results(exam_id: uuid.UUID, db: Db, ctx: Member, class_id: uuid.UUID | None = None, section_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    exam = service.need_exam(db, exam_id)
    # Before publishing, results are visible only to those who review them.
    if exam.status != "published" and not (ctx.can("exams.verify") or ctx.can("exams.publish")):
        raise conflict("Results have not been published yet.")
    return _results(db, ctx, exam, class_id, section_id)


@router.get("/exams/{exam_id}/results/export", dependencies=[require("reports.export", "exams.manage")])
def export_results(exam_id: uuid.UUID, db: Db, ctx: Member, class_id: uuid.UUID | None = None, format: Literal["xlsx", "csv"] = "xlsx") -> Response:
    exam = service.need_exam(db, exam_id, "review", "approved", "published")
    rows = _results(db, ctx, exam, class_id, None)
    subjects = list(dict.fromkeys(s["subject"] for r in rows for s in r["subjects"]))
    table = []
    for row in rows:
        by = {s["subject"]: s for s in row["subjects"]}
        table.append([row["section"], row["admission_no"], row["student"], *((by[s]["total"] if by[s]["state"] == "scored" else by[s]["grade"]) if s in by else "" for s in subjects), row["total"], row["max_marks"], row["percent"], row["grade"], row["outcome"]])
    audit(db, ctx, "exams.export", "exams", exam.id, summary=f"Exported results of {exam.name}")
    return table_response(f"{exam.name} results", ["Class", "Admission number", "Student", *subjects, "Total", "Out of", "Percent", "Grade", "Result"], table, format)


@router.get("/exams/{exam_id}/analytics", dependencies=[require("exams.read")])
def analytics(exam_id: uuid.UUID, db: Db, ctx: Member, class_id: uuid.UUID | None = None) -> dict[str, Any]:
    exam = service.need_exam(db, exam_id)
    if exam.status != "published" and not (ctx.can("exams.verify") or ctx.can("exams.publish")):
        raise conflict("Results have not been published yet.")
    return service.analytics(db, exam, class_id)


# Rechecks, co-scholastic grades and report cards -----------------------------------------------------------

@router.get("/exam-rechecks", dependencies=[require("exams.manage")])
def rechecks(db: Db) -> list[dict[str, Any]]:
    return [row_dict(r) | {"student": n, "subject": s, "exam": e, "components": p.components} for r, n, s, e, p in db.execute(
        select(Revaluation, Student.full_name, Subject.name, Exam.name, ExamPaper).join(ExamPaper, ExamPaper.id == Revaluation.paper_id).join(Exam, Exam.id == ExamPaper.exam_id)
        .join(Subject, Subject.id == ExamPaper.subject_id).join(Student, Student.id == Revaluation.student_id).order_by(Revaluation.created_at.desc()).limit(200))]


@router.post("/exam-rechecks/{revaluation_id}/finish", dependencies=[require("exams.manage")])
def finish_recheck(revaluation_id: uuid.UUID, body: RecheckBody, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.finish_revaluation(db, ctx, revaluation_id, body.accept, body.marks, body.response))


@router.get("/co-scholastic/{section_id}", dependencies=[require("exams.read")])
def co_scholastic(section_id: uuid.UUID, db: Db, ctx: Member, term: str = "Annual") -> dict[str, Any]:
    section, year = academics.need_section(db, ctx, section_id), academics.current_year(db)
    rules, people = academics.rules_for_class(db, section.class_id).co_scholastic, academics.roster(db, section_id, year.id)
    grades: dict[uuid.UUID, dict[str, str]] = {}
    for g in db.scalars(select(CoScholasticGrade).where(CoScholasticGrade.academic_year_id == year.id, CoScholasticGrade.term == term, CoScholasticGrade.student_id.in_([p["id"] for p in people]))):
        grades.setdefault(g.student_id, {})[g.area] = g.grade
    return {"areas": rules.areas, "grades": rules.grades, "students": [p | {"values": grades.get(p["id"], {})} for p in people]}


@router.put("/co-scholastic", dependencies=[require("exams.marks", "exams.manage")])
def save_co_scholastic(body: CoBody, db: Db, ctx: Member) -> dict[str, int]:
    return {"saved": service.save_co_scholastic(db, ctx, body.section_id, body.term, [r.model_dump() for r in body.rows])}


@router.get("/report-cards", dependencies=[require("exams.read")])
def report_cards(section_id: uuid.UUID, db: Db, ctx: Member) -> list[dict[str, Any]]:
    academics.need_section(db, ctx, section_id)
    year = academics.current_year(db)
    return [row_dict(c, ("tenant_id", "data")) | {"student": n, "attendance": (c.data.get("attendance") or {}).get("percent")} for c, n in db.execute(
        select(ReportCard, Student.full_name).join(Student, Student.id == ReportCard.student_id).where(ReportCard.academic_year_id == year.id, ReportCard.section_id == section_id).order_by(Student.full_name))]


@router.post("/report-cards/{section_id}/prepare", dependencies=[require("exams.manage")])
def prepare_cards(section_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, int]:
    return {"prepared": service.build_report_cards(db, ctx, academics.current_year(db), section_id)}


@router.post("/report-cards/{section_id}/publish", dependencies=[require("exams.publish")])
def publish_cards(section_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, int]:
    return {"published": service.publish_report_cards(db, ctx, academics.current_year(db), section_id)}


@router.patch("/report-cards/{card_id}/remark", dependencies=[require("exams.marks", "exams.manage")])
def set_remark(card_id: uuid.UUID, body: Remark, db: Db, ctx: Member) -> dict[str, Any]:
    card = db.scalars(select(ReportCard).where(ReportCard.id == card_id).with_for_update()).first()
    if card is None:
        raise not_found("Report card")
    academics.need_section(db, ctx, card.section_id)
    if card.is_published:
        raise conflict("A published report card can't be changed.")
    card.teacher_remark = body.remark
    db.flush()
    return row_dict(card, ("tenant_id", "data"))


def card_html(db: Any, tenant_id: uuid.UUID, card: ReportCard) -> dict[str, Any]:
    from app.modules.academics.models import AcademicYear

    student = db.get_one(Student, card.student_id)
    return {"school": db.get_one(Tenant, tenant_id), "card": card, "data": card.data, "student": student, "year": db.get_one(AcademicYear, card.academic_year_id),
            "section": academics.section_names(db, [card.section_id])[card.section_id]}


@router.get("/report-cards/{card_id}/pdf", dependencies=[require("exams.read")])
def card_pdf(card_id: uuid.UUID, db: Db, ctx: Member) -> Response:
    card = db.get(ReportCard, card_id)
    if card is None:
        raise not_found("Report card")
    academics.need_section(db, ctx, card.section_id)
    context = card_html(db, ctx.tenant, card)
    return pdf_response(f"Report card {context['student'].full_name}", render_pdf("report_card.html", **context))
