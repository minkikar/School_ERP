"""Long document jobs, run by the worker with progress the person can watch."""

import io
import uuid
import zipfile
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.context import Ctx
from app.core.db import after_commit
from app.core.errors import conflict
from app.core.export import file_name, render_pdf
from app.modules.tenancy.models import BackgroundJob


def start(db: Session, ctx: Ctx, kind: str, params: dict[str, Any]) -> BackgroundJob:
    from app import jobs

    job = BackgroundJob(kind=kind, params=params, requested_by=ctx.user_id)
    db.add(job)
    db.flush()
    after_commit(db, lambda: jobs.run_job.send(str(job.id), str(ctx.tenant)))
    return job


def report_cards(db: Session, job: BackgroundJob, params: dict[str, Any]) -> None:
    from app.modules.academics.service import current_year, section_names
    from app.modules.exams.models import ReportCard
    from app.modules.exams.router import card_html

    section_id = uuid.UUID(params["section_id"])
    cards = list(db.scalars(select(ReportCard).where(ReportCard.section_id == section_id, ReportCard.academic_year_id == current_year(db).id)))
    if not cards:
        raise conflict("There are no report cards for this section yet.")
    job.total = len(cards)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for card in cards:
            context = card_html(db, job.tenant_id, card)
            archive.writestr(f"{context['student'].admission_no} {context['student'].full_name}.pdf".replace("/", "-"), render_pdf("report_card.html", **context))
            job.done += 1
    _finish(db, job, buffer.getvalue(), f"Report cards {section_names(db, [section_id])[section_id]}", "zip", "application/zip")


def id_cards(db: Session, job: BackgroundJob, params: dict[str, Any]) -> None:
    from app.modules.academics.service import current_year, section_names
    from app.modules.documents.service import card_rows
    from app.modules.documents.service import id_cards as render

    section_id = uuid.UUID(params["section_id"])
    rows = card_rows(db, section_id, [])
    if not rows:
        raise conflict("This section has no students.")
    job.total = len(rows)
    _finish(db, job, render(db, job.tenant_id, rows, current_year(db).ends_on), f"ID cards {section_names(db, [section_id])[section_id]}", "pdf", "application/pdf")


def _finish(db: Session, job: BackgroundJob, content: bytes, title: str, extension: str, mime: str) -> None:
    file = storage.store_bytes(db, content, file_name(title, extension), mime, user_id=job.requested_by)
    job.file_id, job.message = file.id, title
    db.flush()


HANDLERS: dict[str, Callable[[Session, BackgroundJob, dict[str, Any]], None]] = {"report_cards": report_cards, "id_cards": id_cards}
