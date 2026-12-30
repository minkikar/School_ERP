"""Endpoints for the public website. No sign-in, and nothing about any school's people."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select

from app.core import cache
from app.core.context import PlatformDb, client_ip
from app.core.permissions import FEATURES
from app.modules.academics.models import Board
from app.modules.platform.models import Lead, Plan

router = APIRouter(prefix="/public", tags=["Public"])


class LeadBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["contact", "demo"] = "contact"
    name: Annotated[str, Field(min_length=2, max_length=120)]
    email: EmailStr
    phone: Annotated[str, Field(pattern=r"^\+?[0-9][0-9 \-]{7,17}$")] | None = None
    school: Annotated[str, Field(max_length=160)] = ""
    students: Annotated[str, Field(max_length=40)] = ""
    message: Annotated[str, Field(max_length=4000)] = ""


@router.get("/plans")
def plans(db: PlatformDb) -> list[dict[str, Any]]:
    return [{"code": p.code, "name": p.name, "tagline": p.tagline, "monthly_paise": p.monthly_paise, "annual_paise": p.annual_paise, "student_limit": p.student_limit, "staff_limit": p.staff_limit, "storage_mb": p.storage_mb,
             "trial_days": p.trial_days, "features": [FEATURES[f] for f in FEATURES if f in p.features]} for p in db.scalars(select(Plan).where(Plan.is_public, Plan.is_active).order_by(Plan.position))]


@router.get("/boards")
def boards(db: PlatformDb) -> list[dict[str, str | None]]:
    return [{"code": b.code, "name": b.name, "kind": b.kind, "state": b.state, "evidence": b.evidence} for b in db.scalars(select(Board).order_by(Board.position))]


@router.post("/leads", status_code=202)
def create_lead(body: LeadBody, request: Request, db: PlatformDb) -> dict[str, str]:
    cache.limit("lead", client_ip(request), 5, 3600)
    db.add(Lead(**body.model_dump()))
    return {"message": "Thank you. We'll reply by email."}
