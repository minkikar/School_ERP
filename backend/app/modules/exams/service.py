import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.audit import audit, plain
from app.core.context import Ctx
from app.core.errors import conflict, forbidden, invalid, not_found
from app.modules.academics import rules as engine
from app.modules.academics import service as academics
from app.modules.academics.models import AcademicYear, ClassSubject, SchoolClass, Section, StudentSubject, Subject, TeachingAssignment
from app.modules.communication.service import notify, notify_families, users_with_permission
from app.modules.exams.models import CoScholasticGrade, Exam, ExamPaper, ExamResult, MarkEntry, PaperSection, ReportCard, Revaluation
from app.modules.people.models import Employee, Enrolment, Student

ENTRY_OPEN = ("pending", "in_progress", "returned")
REVALUATION_DAYS = 15


def need_exam(db: Session, exam_id: uuid.UUID, *statuses: str, lock: bool = False) -> Exam:
    query = select(Exam).where(Exam.id == exam_id)
    exam = db.scalars(query.with_for_update() if lock else query).first()
    if exam is None:
        raise not_found("Examination")
    if statuses and exam.status not in statuses:
        raise conflict(f"This can't be done while the examination is {exam.status.replace('_', ' ')}.")
    return exam


# Setting up ------------------------------------------------------------------------------------------------

def add_class(db: Session, exam: Exam, class_id: uuid.UUID, single_max: Decimal | None) -> int:
    """Creates a paper for every scholastic subject of the class, using the class's own marks split."""
    if db.get(SchoolClass, class_id) is None:
        raise not_found("Class")
    rules = academics.rules_for_class(db, class_id)
    present = set(db.scalars(select(ExamPaper.subject_id).where(ExamPaper.exam_id == exam.id, ExamPaper.class_id == class_id)))
    added = 0
    for link, subject in db.execute(select(ClassSubject, Subject).join(Subject, Subject.id == ClassSubject.subject_id).where(
            ClassSubject.class_id == class_id, Subject.kind != "co_scholastic").order_by(ClassSubject.position)):
        if subject.id in present:
            continue
        parts = [engine.Component(code="TH", name="Written test", max=single_max)] if single_max else academics.components_for(link, rules)
        db.add(ExamPaper(exam_id=exam.id, class_id=class_id, subject_id=subject.id, components=[p.model_dump(mode="json") for p in parts], max_marks=sum(p.max for p in parts)))
        added += 1
    db.flush()
    return added


def schedule_paper(db: Session, paper: ExamPaper, values: dict[str, Any]) -> ExamPaper:
    for name, value in values.items():
        setattr(paper, name, value)
    if paper.date and paper.starts_at:
        start = datetime.combine(paper.date, paper.starts_at)
        end = start + timedelta(minutes=paper.minutes)
        for other in db.scalars(select(ExamPaper).where(ExamPaper.id != paper.id, ExamPaper.date == paper.date, ExamPaper.starts_at.is_not(None))):
            begins = datetime.combine(other.date, other.starts_at)  # type: ignore[arg-type]
            if start < begins + timedelta(minutes=other.minutes) and begins < end:
                if other.class_id == paper.class_id:
                    raise conflict("This class already has a paper at that time.", "class_clash")
                if paper.room_id and other.room_id == paper.room_id:
                    raise conflict("That room is being used for another paper at that time.", "room_clash")
    db.flush()
    return paper


def move(db: Session, ctx: Ctx, exam: Exam, target: str) -> Exam:
    allowed = {"draft": {"scheduled"}, "scheduled": {"draft", "marks_entry"}, "marks_entry": {"review"}, "review": {"approved", "marks_entry"}, "approved": {"published", "review"}, "published": set()}
    if target not in allowed[exam.status]:
        raise conflict(f"An examination can't move from {exam.status.replace('_', ' ')} to {target.replace('_', ' ')}.")
    papers = list(db.scalars(select(ExamPaper).where(ExamPaper.exam_id == exam.id)))
    if not papers:
        raise conflict("Add at least one class to this examination first.")
    if target == "scheduled" and exam.status == "draft":
        if any(p.date is None for p in papers):
            raise conflict("Give every paper a date before announcing the schedule.")
        exam.starts_on, exam.ends_on = min(p.date for p in papers), max(p.date for p in papers)  # type: ignore[type-var]
        notify_families(db, _students(db, exam, papers), "exam_schedule", f"{exam.name}: schedule announced", f"Papers run from {exam.starts_on:%d %b} to {exam.ends_on:%d %b %Y}.", "/family/exams", include_students=True)
    elif target == "marks_entry" and exam.status == "scheduled":
        _open_entry(db, exam, papers)
    elif target == "review":
        waiting = db.scalar(select(func.count(PaperSection.id)).join(ExamPaper, ExamPaper.id == PaperSection.paper_id).where(ExamPaper.exam_id == exam.id, PaperSection.status != "verified"))
        if waiting and exam.status == "marks_entry":
            raise conflict(f"{waiting} mark sheets are not verified yet.")
        compute(db, exam)
        notify(db, users_with_permission(db, "exams.publish"), "approval", f"Results to approve: {exam.name}", "", f"/app/exams/{exam.id}")
    elif target == "approved":
        ctx.need("exams.publish")
        exam.approved_by, exam.approved_at = ctx.user_id, datetime.now(UTC)
    elif target == "published":
        ctx.need("exams.publish")
        compute(db, exam)
        exam.published_at = datetime.now(UTC)
        notify_families(db, db.scalars(select(ExamResult.student_id).where(ExamResult.exam_id == exam.id)), "exam_result", f"{exam.name}: {{student}}'s results are ready", "Open Satrika to see marks and grades.", "/family/results", include_students=True)
    before, exam.status = exam.status, target
    audit(db, ctx, "exams.status", "exams", exam.id, summary=f"{exam.name}: {before.replace('_', ' ')} to {target.replace('_', ' ')}")
    db.flush()
    return exam


def _students(db: Session, exam: Exam, papers: list[ExamPaper]) -> list[uuid.UUID]:
    return list(db.scalars(select(Enrolment.student_id).where(Enrolment.academic_year_id == exam.academic_year_id, Enrolment.status == "enrolled",
                                                              Enrolment.class_id.in_({p.class_id for p in papers}))))


def _open_entry(db: Session, exam: Exam, papers: list[ExamPaper]) -> None:
    teachers = {(t.section_id, t.subject_id): t.employee_id for t in db.scalars(select(TeachingAssignment).where(TeachingAssignment.academic_year_id == exam.academic_year_id))}
    occupied = set(db.scalars(select(Enrolment.section_id).where(Enrolment.academic_year_id == exam.academic_year_id, Enrolment.status == "enrolled")))
    existing = set(db.execute(select(PaperSection.paper_id, PaperSection.section_id)).tuples().all())
    told = set()
    for section in db.scalars(select(Section).where(Section.class_id.in_({p.class_id for p in papers}), Section.id.in_(occupied))):
        for paper in papers:
            if paper.class_id == section.class_id and (paper.id, section.id) not in existing:
                evaluator = teachers.get((section.id, paper.subject_id))
                db.add(PaperSection(paper_id=paper.id, section_id=section.id, evaluator_id=evaluator))
                told.add(evaluator)
    db.flush()
    notify(db, db.scalars(select(Employee.user_id).where(Employee.id.in_(told - {None}))), "general", f"Marks entry is open: {exam.name}", "", "/app/exams/marks")


# Marks -----------------------------------------------------------------------------------------------------

def _sheet(db: Session, ctx: Ctx, sheet_id: uuid.UUID, lock: bool = False) -> tuple[PaperSection, ExamPaper, Exam]:
    query = select(PaperSection).where(PaperSection.id == sheet_id)
    sheet = db.scalars(query.with_for_update() if lock else query).first()
    if sheet is None:
        raise not_found("Mark sheet")
    paper = db.get_one(ExamPaper, sheet.paper_id)
    mine = sheet.evaluator_id == ctx.employee_id and ctx.employee_id is not None
    if not (mine or ctx.can("exams.manage") or ctx.can("exams.verify") or academics.teaches(db, ctx, sheet.section_id, paper.subject_id)):
        raise forbidden("This mark sheet belongs to another teacher.")
    return sheet, paper, db.get_one(Exam, paper.exam_id)


def my_sheets(db: Session, ctx: Ctx, exam_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    query = (select(PaperSection, ExamPaper, Exam.name, Exam.status, Subject.name.label("subject"), Employee.full_name).join(ExamPaper, ExamPaper.id == PaperSection.paper_id)
             .join(Exam, Exam.id == ExamPaper.exam_id).join(Subject, Subject.id == ExamPaper.subject_id).outerjoin(Employee, Employee.id == PaperSection.evaluator_id))
    query = query.where(Exam.id == exam_id) if exam_id else query.where(Exam.status == "marks_entry")
    if not (ctx.can("exams.manage") or ctx.can("exams.verify")):
        query = query.where(PaperSection.evaluator_id == ctx.employee_id)
    names = academics.section_names(db)
    entered = dict(db.execute(select(PaperSection.id, func.count(MarkEntry.id)).join(MarkEntry, (MarkEntry.paper_id == PaperSection.paper_id) & (MarkEntry.section_id == PaperSection.section_id)).group_by(PaperSection.id)).tuples().all())
    return sorted(({"id": s.id, "exam": exam, "exam_id": p.exam_id, "exam_status": status, "section": names[s.section_id], "section_id": s.section_id, "class_id": p.class_id, "subject": subject,
                    "evaluator": teacher, "status": s.status, "remarks": s.remarks, "date": p.date, "entered": entered.get(s.id, 0), "max_marks": float(p.max_marks)}
                   for s, p, exam, status, subject, teacher in db.execute(query)), key=lambda r: (r["exam"], r["section"], r["subject"]))


def read_sheet(db: Session, ctx: Ctx, sheet_id: uuid.UUID) -> dict[str, Any]:
    sheet, paper, exam = _sheet(db, ctx, sheet_id)
    entries = {e.student_id: e for e in db.scalars(select(MarkEntry).where(MarkEntry.paper_id == paper.id, MarkEntry.section_id == sheet.section_id))}
    people = academics.students_taking(db, sheet.section_id, exam.academic_year_id, paper.subject_id)
    entered_by = {e.entered_by for e in entries.values()}
    return {"id": sheet.id, "exam": exam.name, "exam_id": exam.id, "exam_status": exam.status, "status": sheet.status, "remarks": sheet.remarks, "section": academics.section_names(db, [sheet.section_id])[sheet.section_id],
            "subject": db.get_one(Subject, paper.subject_id).name, "components": paper.components, "max_marks": float(paper.max_marks),
            "editable": exam.status == "marks_entry" and sheet.status in ENTRY_OPEN and (ctx.can("exams.marks") or ctx.can("exams.manage")),
            "can_verify": exam.status == "marks_entry" and sheet.status == "submitted" and ctx.can("exams.verify") and ctx.user_id not in entered_by,
            "students": [p | {"marks": entries[p["id"]].marks if p["id"] in entries else {}, "state": entries[p["id"]].state if p["id"] in entries else "scored",
                              "total": float(entries[p["id"]].total) if p["id"] in entries and entries[p["id"]].total is not None else None} for p in people]}


def clean_marks(components: list[dict[str, Any]], marks: dict[str, Any], state: str, who: str) -> tuple[dict[str, str], Decimal | None]:
    """Validates one student's marks. Marks are kept as text so 61.5 never becomes 61.499999."""
    if state != "scored":
        return {}, Decimal(0) if state in ("absent", "medical") else None
    limits = {c["code"]: Decimal(str(c["max"])) for c in components}
    if set(marks) - set(limits):
        raise invalid(f"{who}: unknown marks column.", marks="Reload the page.")
    clean: dict[str, str] = {}
    for code, raw in marks.items():
        if raw is None or raw == "":
            continue
        try:
            value = Decimal(str(raw))
        except InvalidOperation as exc:
            raise invalid(f"{who}: “{raw}” is not a number.", marks="Enter numbers only.") from exc
        if not value.is_finite() or value < 0 or value > limits[code]:
            raise invalid(f"{who}: marks for this part must be from 0 to {limits[code]:g}.", marks="Outside the allowed range.")
        if value != value.quantize(Decimal("0.01")):
            raise invalid(f"{who}: use at most two decimal places.", marks="Too many decimals.")
        clean[code] = str(value)
    return clean, sum((Decimal(v) for v in clean.values()), Decimal(0)) if len(clean) == len(limits) else None


def save_marks(db: Session, ctx: Ctx, sheet_id: uuid.UUID, rows: list[dict[str, Any]], submit: bool) -> dict[str, Any]:
    sheet, paper, exam = _sheet(db, ctx, sheet_id, lock=True)
    if exam.status != "marks_entry" or sheet.status not in ENTRY_OPEN:
        raise conflict("Marks for this paper are locked. Ask the examination coordinator to return the sheet.")
    people = {p["id"]: p for p in academics.students_taking(db, sheet.section_id, exam.academic_year_id, paper.subject_id)}
    entries = {e.student_id: e for e in db.scalars(select(MarkEntry).where(MarkEntry.paper_id == paper.id, MarkEntry.section_id == sheet.section_id))}
    changes: dict[str, list[Any]] = {}
    for row in rows:
        person = people.get(row["student_id"])
        if person is None:
            raise invalid("The class list has changed. Reload the page.", marks="A student is no longer in this section.")
        marks, total = clean_marks(paper.components, row["marks"], row["state"], person["full_name"])
        entry = entries.get(row["student_id"])
        if entry is None:
            if not marks and row["state"] == "scored":
                continue
            entry = entries[row["student_id"]] = MarkEntry(paper_id=paper.id, student_id=row["student_id"], section_id=sheet.section_id)
            db.add(entry)
        elif entry.marks != marks or entry.state != row["state"]:
            changes[person["full_name"]] = [entry.marks | {"state": entry.state}, marks | {"state": row["state"]}]
        entry.marks, entry.total, entry.state, entry.entered_by = marks, total, row["state"], ctx.user_id
    db.flush()
    if submit:
        missing = [p["full_name"] for i, p in people.items() if i not in entries or (entries[i].state == "scored" and entries[i].total is None)]
        if missing:
            raise conflict(f"Marks are missing for {len(missing)} students, starting with {missing[0]}. Enter marks or mark them absent.", "marks_missing")
        sheet.status, sheet.submitted_at = "submitted", datetime.now(UTC)
        notify(db, users_with_permission(db, "exams.verify"), "approval", f"Marks to verify: {academics.section_names(db, [sheet.section_id])[sheet.section_id]}, {db.get_one(Subject, paper.subject_id).name}", exam.name, f"/app/exams/marks/{sheet.id}")
    else:
        sheet.status = "in_progress"
    audit(db, ctx, "exams.marks_submit" if submit else "exams.marks", "paper_sections", sheet.id, changes=changes, summary=f"{'Submitted' if submit else 'Saved'} marks for {len(entries)} students")
    return read_sheet(db, ctx, sheet_id)


def review_sheet(db: Session, ctx: Ctx, sheet_id: uuid.UUID, approve: bool, remarks: str) -> dict[str, Any]:
    sheet, paper, exam = _sheet(db, ctx, sheet_id, lock=True)
    if exam.status != "marks_entry" or sheet.status not in ("submitted", "verified"):
        raise conflict("Only a submitted mark sheet can be reviewed.")
    if approve and db.scalar(select(MarkEntry.id).where(MarkEntry.paper_id == paper.id, MarkEntry.section_id == sheet.section_id, MarkEntry.entered_by == ctx.user_id).limit(1)):
        raise forbidden("Someone else must verify marks you entered.")
    if not approve and not remarks:
        raise invalid("Say what needs correcting.", remarks="This is required.")
    sheet.status, sheet.remarks, sheet.verified_by = "verified" if approve else "returned", remarks, ctx.user_id if approve else None
    if not approve and sheet.evaluator_id:
        notify(db, [db.get_one(Employee, sheet.evaluator_id).user_id], "general", f"Marks returned: {db.get_one(Subject, paper.subject_id).name}", remarks, f"/app/exams/marks/{sheet.id}")
    audit(db, ctx, "exams.verify", "paper_sections", sheet.id, summary=f"Mark sheet {sheet.status}")
    db.flush()
    return read_sheet(db, ctx, sheet_id)


# Results ---------------------------------------------------------------------------------------------------

def compute(db: Session, exam: Exam, only: uuid.UUID | None = None) -> int:
    """Works out every student's result from the marks and the rules of their class."""
    papers: dict[uuid.UUID, list[ExamPaper]] = defaultdict(list)
    for paper in db.scalars(select(ExamPaper).where(ExamPaper.exam_id == exam.id)):
        papers[paper.class_id].append(paper)
    marks = {(m.paper_id, m.student_id): m for m in db.scalars(select(MarkEntry).join(ExamPaper, ExamPaper.id == MarkEntry.paper_id).where(ExamPaper.exam_id == exam.id))}
    subjects = {s.id: s for s in db.scalars(select(Subject))}
    links = {(c.class_id, c.subject_id): c for c in db.scalars(select(ClassSubject))}
    chosen = set(db.execute(select(StudentSubject.student_id, StudentSubject.class_subject_id).where(StudentSubject.academic_year_id == exam.academic_year_id)).tuples().all())
    results = {r.student_id: r for r in db.scalars(select(ExamResult).where(ExamResult.exam_id == exam.id))}
    count = 0
    for class_id, class_papers in papers.items():
        rules = academics.rules_for_class(db, class_id)
        enrolled = db.execute(select(Enrolment.student_id, Enrolment.section_id).where(Enrolment.academic_year_id == exam.academic_year_id, Enrolment.class_id == class_id, Enrolment.status.in_(("enrolled", "promoted", "retained", "completed"))))
        for student_id, section_id in enrolled:
            if only and student_id != only:
                continue
            rows, compulsory_failed = [], False
            for paper in sorted(class_papers, key=lambda p: getattr(links.get((class_id, p.subject_id)), "position", 99)):
                link, entry = links.get((class_id, paper.subject_id)), marks.get((paper.id, student_id))
                if entry is None and link and link.is_optional and (student_id, link.id) not in chosen:
                    continue
                parts = [engine.Component.model_validate(c) for c in paper.components]
                scored = engine.score_subject(rules, parts, entry.marks if entry else {}, entry.state if entry else "scored")
                compulsory_failed |= bool(link and link.is_compulsory_pass and scored["passed"] is False)
                rows.append({"subject_id": str(paper.subject_id), "subject": subjects[paper.subject_id].name, "code": subjects[paper.subject_id].code, "marks": entry.marks if entry else {},
                             "state": entry.state if entry else "missing", "components": [{"code": c.code, "name": c.name, "max": float(c.max)} for c in parts], **scored})
            total = sum((r["total"] or Decimal(0) for r in rows if r["counts"]), Decimal(0))
            maximum = sum((r["max"] for r in rows if r["counts"]), Decimal(0))
            overall = engine.percent(total, maximum)
            result = results.get(student_id) or ExamResult(exam_id=exam.id, student_id=student_id, class_id=class_id, section_id=section_id)
            result.section_id, result.total, result.max_marks, result.percent = section_id, total, maximum, overall
            result.outcome = engine.decide(rules, rows, overall, compulsory_failed=compulsory_failed)
            result.grade = engine.grade_for(rules, overall) if maximum and result.outcome != "incomplete" else ""
            result.subjects = [{k: float(v) if isinstance(v, Decimal) else v for k, v in r.items()} for r in rows]
            result.section_rank = None
            db.add(result)
            results[student_id] = result
            count += 1
        if rules.show_rank:
            _rank([r for r in results.values() if r.class_id == class_id])
    db.flush()
    return count


def _rank(results: list[ExamResult]) -> None:
    """Rank within each section. Equal marks share a rank, and the next rank is skipped."""
    by_section: dict[uuid.UUID, list[ExamResult]] = defaultdict(list)
    for result in results:
        if result.outcome != "incomplete":
            by_section[result.section_id].append(result)
    for rows in by_section.values():
        rows.sort(key=lambda r: -r.percent)
        for index, row in enumerate(rows):
            row.section_rank = rows[index - 1].section_rank if index and rows[index - 1].percent == row.percent else index + 1


def analytics(db: Session, exam: Exam, class_id: uuid.UUID | None = None) -> dict[str, Any]:
    query = select(ExamResult).where(ExamResult.exam_id == exam.id)
    results = list(db.scalars(query.where(ExamResult.class_id == class_id) if class_id else query))
    names = academics.section_names(db)
    subject_marks: dict[str, list[float]] = defaultdict(list)
    subject_pass: dict[str, list[bool]] = defaultdict(list)
    sections: dict[uuid.UUID, list[ExamResult]] = defaultdict(list)
    for result in results:
        sections[result.section_id].append(result)
        for row in result.subjects:
            if row["counts"] and row["percent"] is not None:
                subject_marks[row["subject"]].append(row["percent"])
                subject_pass[row["subject"]].append(bool(row["passed"]))
    finished = [r for r in results if r.outcome != "incomplete"]
    grades = Counter(r.grade for r in finished if r.grade)
    return {
        "students": len(results), "incomplete": len(results) - len(finished), "average": round(float(sum(r.percent for r in finished)) / len(finished), 1) if finished else None,
        "pass_percent": round(sum(r.outcome == "pass" for r in finished) * 100 / len(finished), 1) if finished else None, "outcomes": dict(Counter(r.outcome for r in results)),
        "grades": [{"grade": g, "students": n} for g, n in sorted(grades.items())],
        "subjects": sorted(({"subject": s, "average": round(sum(v) / len(v), 1), "highest": max(v), "lowest": min(v), "pass_percent": round(sum(subject_pass[s]) * 100 / len(v), 1)} for s, v in subject_marks.items()), key=lambda r: r["average"]),
        "sections": sorted(({"section": names[i], "students": len(rows), "average": round(float(sum(r.percent for r in rows)) / len(rows), 1), "pass_percent": round(sum(r.outcome == "pass" for r in rows) * 100 / len(rows), 1)}
                            for i, rows in sections.items()), key=lambda r: str(r["section"])),
    }


# After publishing ------------------------------------------------------------------------------------------

def request_revaluation(db: Session, user_id: uuid.UUID, student_id: uuid.UUID, paper_id: uuid.UUID, reason: str) -> Revaluation:
    paper = db.get(ExamPaper, paper_id)
    exam = db.get(Exam, paper.exam_id) if paper else None
    entry = db.scalars(select(MarkEntry).where(MarkEntry.paper_id == paper_id, MarkEntry.student_id == student_id)).first()
    if paper is None or exam is None or entry is None or exam.status != "published":
        raise not_found("Published result")
    if exam.published_at and datetime.now(UTC) - exam.published_at > timedelta(days=REVALUATION_DAYS):
        raise conflict(f"Rechecking can be requested within {REVALUATION_DAYS} days of the results.")
    if db.scalar(select(Revaluation.id).where(Revaluation.paper_id == paper_id, Revaluation.student_id == student_id)):
        raise conflict("Rechecking has already been requested for this paper.")
    row = Revaluation(paper_id=paper_id, student_id=student_id, reason=reason, old_total=entry.total, requested_by=user_id)
    db.add(row)
    db.flush()
    notify(db, users_with_permission(db, "exams.manage"), "approval", f"Recheck requested: {db.get_one(Student, student_id).full_name}", reason, "/app/exams/rechecks")
    return row


def finish_revaluation(db: Session, ctx: Ctx, revaluation_id: uuid.UUID, accept: bool, marks: dict[str, Any], response: str) -> Revaluation:
    row = db.scalars(select(Revaluation).where(Revaluation.id == revaluation_id).with_for_update()).first()
    if row is None or row.status not in ("requested", "accepted"):
        raise conflict("This request has already been closed.")
    paper, student = db.get_one(ExamPaper, row.paper_id), db.get_one(Student, row.student_id)
    if accept:
        entry = db.scalars(select(MarkEntry).where(MarkEntry.paper_id == paper.id, MarkEntry.student_id == student.id).with_for_update()).one()
        clean, total = clean_marks(paper.components, marks, "scored", student.full_name)
        if total is None:
            raise invalid("Enter marks for every part.", marks="This is required.")
        audit(db, ctx, "exams.revaluation", "mark_entries", entry.id, summary=f"Marks changed after recheck for {student.full_name}", changes={"marks": [entry.marks, clean], "total": [plain(entry.total), plain(total)]})
        entry.marks, entry.total, entry.state, entry.entered_by = clean, total, "scored", ctx.user_id
        db.flush()
        compute(db, db.get_one(Exam, paper.exam_id), only=student.id)
        row.new_total = total
    row.status, row.response, row.handled_by = "completed" if accept else "rejected", response, ctx.user_id
    notify_families(db, [student.id], "exam_result", "Recheck finished for {student}", response, "/family/results")
    db.flush()
    return row


def build_report_cards(db: Session, ctx: Ctx, year: AcademicYear, section_id: uuid.UUID) -> int:
    """Combines the year's published examinations by weight, with attendance and co-scholastic grades."""
    from app.modules.attendance.service import summaries

    section = db.get(Section, section_id)
    if section is None:
        raise not_found("Section")
    exams = list(db.scalars(select(Exam).where(Exam.academic_year_id == year.id, Exam.status == "published", Exam.weight > 0).order_by(Exam.starts_on)))
    results: dict[uuid.UUID, dict[uuid.UUID, ExamResult]] = defaultdict(dict)
    for result in db.scalars(select(ExamResult).where(ExamResult.exam_id.in_([e.id for e in exams]), ExamResult.section_id == section_id)):
        results[result.student_id][result.exam_id] = result
    if not results:
        raise conflict("Publish at least one examination for this class before preparing report cards.")
    rules = academics.rules_for_class(db, section.class_id)
    links = {str(c.subject_id): c for c in db.scalars(select(ClassSubject).where(ClassSubject.class_id == section.class_id))}
    people = academics.roster(db, section_id, year.id)
    attendance = summaries(db, [p["id"] for p in people], year.starts_on, min(year.ends_on, date.today()))
    extra: dict[uuid.UUID, dict[str, str]] = defaultdict(dict)
    for grade in db.scalars(select(CoScholasticGrade).where(CoScholasticGrade.academic_year_id == year.id, CoScholasticGrade.student_id.in_([p["id"] for p in people]))):
        extra[grade.student_id][grade.area] = grade.grade
    cards = {c.student_id: c for c in db.scalars(select(ReportCard).where(ReportCard.academic_year_id == year.id, ReportCard.section_id == section_id))}
    count = 0
    for person in people:
        own = results.get(person["id"])
        if not own or (person["id"] in cards and cards[person["id"]].is_published):
            continue
        combined: dict[str, dict[str, Any]] = {}
        for exam in exams:
            if exam.id not in own:
                continue
            for row in own[exam.id].subjects:
                if not row["counts"] or row["percent"] is None:
                    continue
                cell = combined.setdefault(row["subject_id"], {"subject": row["subject"], "exams": {}, "sum": Decimal(0), "weight": Decimal(0)})
                cell["exams"][str(exam.id)] = {"total": row["total"], "max": row["max"], "percent": row["percent"], "grade": row["grade"]}
                cell["sum"] += Decimal(str(row["percent"])) * exam.weight
                cell["weight"] += exam.weight
        subjects, scored, compulsory_failed = [], [], False
        for subject_id, cell in combined.items():
            value = (cell["sum"] / cell["weight"]).quantize(Decimal("0.01"))
            passed = value >= rules.passing.subject_percent
            compulsory_failed |= bool(subject_id in links and links[subject_id].is_compulsory_pass and not passed)
            scored.append({"counts": True, "passed": passed})
            subjects.append({"subject": cell["subject"], "exams": cell["exams"], "percent": float(value), "grade": engine.grade_for(rules, value), "passed": passed})
        overall = (sum((Decimal(str(s["percent"])) for s in subjects), Decimal(0)) / len(subjects)).quantize(Decimal("0.01")) if subjects else Decimal(0)
        card = cards.get(person["id"]) or ReportCard(academic_year_id=year.id, student_id=person["id"], section_id=section_id)
        card.percent, card.outcome = overall, engine.decide(rules, scored, overall, compulsory_failed=compulsory_failed)
        card.grade = engine.grade_for(rules, overall) if subjects else ""
        card.data = {"exams": [{"id": str(e.id), "name": e.name, "weight": float(e.weight)} for e in exams], "subjects": subjects, "attendance": attendance.get(person["id"]),
                     "co_scholastic": extra[person["id"]], "bands": [b.model_dump(mode="json") for b in rules.bands], "show_marks": rules.show_marks, "result_words": rules.result_words}
        db.add(card)
        count += 1
    db.flush()
    audit(db, ctx, "exams.report_cards", "sections", section_id, summary=f"Prepared {count} report cards")
    return count


def publish_report_cards(db: Session, ctx: Ctx, year: AcademicYear, section_id: uuid.UUID) -> int:
    cards = list(db.scalars(select(ReportCard).where(ReportCard.academic_year_id == year.id, ReportCard.section_id == section_id, ReportCard.is_published.is_(False)).with_for_update()))
    if not cards:
        raise conflict("There are no unpublished report cards for this section.")
    for card in cards:
        card.is_published, card.published_at = True, datetime.now(UTC)
    notify_families(db, [c.student_id for c in cards], "exam_result", "{student}'s report card is ready", f"Academic year {year.name}", "/family/results", include_students=True)
    audit(db, ctx, "exams.report_cards_publish", "sections", section_id, summary=f"Published {len(cards)} report cards")
    return len(cards)


def save_co_scholastic(db: Session, ctx: Ctx, section_id: uuid.UUID, term: str, rows: list[dict[str, Any]]) -> int:
    section, year = academics.need_section(db, ctx, section_id), academics.current_year(db)
    rules, people = academics.rules_for_class(db, section.class_id), {p["id"] for p in academics.roster(db, section_id, year.id)}
    for row in rows:
        if row["student_id"] not in people or row["area"] not in rules.co_scholastic.areas or row["grade"] not in rules.co_scholastic.grades:
            raise invalid("Choose areas and grades from the list.", grades="Not valid for this class.")
        db.execute(delete(CoScholasticGrade).where(CoScholasticGrade.academic_year_id == year.id, CoScholasticGrade.term == term, CoScholasticGrade.student_id == row["student_id"], CoScholasticGrade.area == row["area"]))
        db.add(CoScholasticGrade(academic_year_id=year.id, term=term, entered_by=ctx.user_id, **row))
    db.flush()
    audit(db, ctx, "exams.co_scholastic", "sections", section_id, summary=f"Saved {len(rows)} co-scholastic grades")
    return len(rows)
