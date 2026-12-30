"""Who is asking, for which school, and what they may do.

The school always comes from the signed-in session on the server. No endpoint reads a tenant id from the
request.
"""

import uuid
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import cache
from app.core.db import platform_session, tenant_session
from app.core.errors import AppError, forbidden
from app.core.permissions import PORTAL_PRIORITY, allowed_by_plan
from app.core.security import read_access_token

CONTEXT_SECONDS = 120
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Ctx:
    user_id: uuid.UUID
    session_id: uuid.UUID
    name: str
    email: str | None = None
    platform_role: str | None = None
    tenant_id: uuid.UUID | None = None
    tenant_name: str | None = None
    tenant_status: str | None = None
    membership_id: uuid.UUID | None = None
    portal: str = "none"
    scope: str = "none"
    roles: list[str] = field(default_factory=list)
    permissions: set[str] = field(default_factory=set)
    features: set[str] = field(default_factory=set)
    employee_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    guardian_id: uuid.UUID | None = None
    must_change_password: bool = False
    version: str = "0"
    ip: str = ""

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def need(self, permission: str) -> None:
        if permission not in self.permissions:
            raise forbidden()

    @property
    def tenant(self) -> uuid.UUID:
        if self.tenant_id is None:
            raise forbidden("Choose a school first.")
        return self.tenant_id


_UUIDS = ("user_id", "session_id", "tenant_id", "membership_id", "employee_id", "student_id", "guardian_id")


def _dump(ctx: Ctx) -> dict[str, Any]:
    data = asdict(ctx)
    data.pop("ip")
    return data | {"permissions": sorted(ctx.permissions), "features": sorted(ctx.features)}


def _load(data: dict[str, Any]) -> Ctx:
    for name in _UUIDS:
        data[name] = uuid.UUID(data[name]) if data.get(name) else None
    data["permissions"], data["features"] = set(data["permissions"]), set(data["features"])
    return Ctx(**data)


def build_context(session_id: uuid.UUID, user_id: uuid.UUID) -> Ctx:
    from app.modules.identity.models import AuthSession, Membership, MembershipRole, Role, RolePermission, User
    from app.modules.people.models import Employee, Guardian, Student
    from app.modules.platform.service import plan_features
    from app.modules.tenancy.models import Tenant

    expired = AppError(401, "unauthenticated", "Your session has ended. Sign in again.")
    with platform_session() as db:
        auth = db.get(AuthSession, session_id)
        user = db.get(User, user_id)
        if not auth or not user or auth.user_id != user.id or auth.revoked_at or user.status != "active":
            raise expired
        ctx = Ctx(user_id=user.id, session_id=auth.id, name=user.full_name, email=user.email,
                  platform_role=user.platform_role, must_change_password=user.must_change_password)
        membership = db.get(Membership, auth.membership_id) if auth.membership_id else None
        if membership is None or membership.status != "active":
            return ctx
        tenant = db.get_one(Tenant, membership.tenant_id)
        ctx.tenant_id, ctx.tenant_name, ctx.tenant_status = tenant.id, tenant.name, tenant.status
        ctx.membership_id, ctx.version = membership.id, cache.tenant_version(tenant.id)
        roles = db.scalars(select(Role).join(MembershipRole, MembershipRole.role_id == Role.id)
                           .where(MembershipRole.membership_id == membership.id)).all()
        granted = set(db.scalars(select(RolePermission.permission)
                                 .where(RolePermission.role_id.in_([r.id for r in roles]))))
        ctx.features = plan_features(db, tenant.id)
        ctx.permissions = allowed_by_plan(granted, ctx.features)
        ctx.roles = sorted(r.name for r in roles)
        held = {r.portal for r in roles}
        ctx.portal = next((p for p in PORTAL_PRIORITY if p in held), "none")
        scopes = {r.scope for r in roles}
        ctx.scope = next((s for s in ("school", "assigned", "family") if s in scopes), "none")
        for model, name in ((Employee, "employee_id"), (Student, "student_id"), (Guardian, "guardian_id")):
            setattr(ctx, name, db.scalar(select(model.id).where(
                model.tenant_id == tenant.id, model.user_id == user.id, model.deleted_at.is_(None))))
        return ctx


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def current_user(request: Request) -> Ctx:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError(401, "unauthenticated", "Sign in to continue.")
    claims = read_access_token(token)
    session_id, user_id = uuid.UUID(claims["sid"]), uuid.UUID(claims["sub"])
    key = f"ctx:{session_id}"
    cached = cache.get_json(key)
    if cached and (not cached.get("tenant_id") or cached["version"] == cache.tenant_version(cached["tenant_id"])):
        ctx = _load(cached)
    else:
        ctx = build_context(session_id, user_id)
        cache.set_json(key, _dump(ctx), CONTEXT_SECONDS)
    ctx.ip = client_ip(request)
    request.state.user_id = ctx.user_id
    return ctx


User = Annotated[Ctx, Depends(current_user)]


def current_member(request: Request, ctx: User) -> Ctx:
    if ctx.tenant_id is None:
        raise forbidden("Your account is not linked to a school.")
    if ctx.must_change_password:
        raise AppError(403, "password_change_required", "Set a new password before you continue.")
    if ctx.tenant_status == "suspended":
        raise AppError(403, "school_suspended", "This school's account is suspended. Contact Satrika support.")
    if ctx.tenant_status == "cancelled" and request.method not in READ_METHODS:
        raise AppError(403, "read_only", "This subscription has ended. Records are read-only.")
    return ctx


Member = Annotated[Ctx, Depends(current_member)]


def require(*permissions: str) -> Any:
    """Dependency: the signed-in person must hold at least one of these permissions."""

    def check(ctx: Member) -> Ctx:
        if not any(p in ctx.permissions for p in permissions):
            raise forbidden()
        return ctx

    return Depends(check)


def require_platform(*roles: str) -> Any:
    def check(ctx: User) -> Ctx:
        if ctx.platform_role is None or (roles and ctx.platform_role not in (*roles, "owner")):
            raise forbidden()
        return ctx

    return Depends(check)


def _tenant_db(ctx: Member) -> Iterator[Session]:
    with tenant_session(ctx.tenant) as db:
        yield db


def _platform_db() -> Iterator[Session]:
    with platform_session() as db:
        yield db


# scope="function" commits before the response is sent, so a client never sees success for a failed commit.
Db = Annotated[Session, Depends(_tenant_db, scope="function")]
PlatformDb = Annotated[Session, Depends(_platform_db, scope="function")]
ScopeFn = Callable[[Session, Ctx, Any], Any]
