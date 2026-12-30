import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Cookie, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, func, or_, select

from app.core import cache
from app.core.audit import audit
from app.core.config import settings
from app.core.context import Ctx, Db, Member, User, client_ip, require
from app.core.crud import page_body, row_dict
from app.core.db import after_commit, platform_session, tenant_session
from app.core.errors import AppError, conflict, forbidden, invalid, not_found
from app.core.permissions import ALL_PERMISSIONS, CONFIDENTIAL, FEATURES, MODULES, PORTALS
from app.core.security import check_password_strength, hash_password, issue_access_token, verify_password
from app.modules.identity import models as m
from app.modules.identity import service

router = APIRouter()
COOKIE, COOKIE_PATH = "satrika_session", "/api/v1/auth"
Text = Annotated[str, Field(min_length=1, max_length=160)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SignIn(Body):
    identifier: Text
    password: Annotated[str, Field(min_length=1, max_length=200)]


class Registration(Body):
    school_name: Text
    your_name: Text
    email: EmailStr
    phone: Annotated[str, Field(pattern=r"^\+?[0-9][0-9 \-]{7,17}$")]
    password: Annotated[str, Field(min_length=10, max_length=128)]
    city: Annotated[str, Field(min_length=1, max_length=80)]
    state: Annotated[str, Field(min_length=1, max_length=80)]
    board_code: Annotated[str, Field(max_length=40)]
    accept_terms: Literal[True]


class Email(Body):
    email: EmailStr


class Token(Body):
    token: Annotated[str, Field(min_length=20, max_length=200)]


class TokenPassword(Token):
    password: Annotated[str, Field(min_length=10, max_length=128)]


class PasswordChange(Body):
    current: Annotated[str, Field(min_length=1, max_length=200)]
    password: Annotated[str, Field(min_length=10, max_length=128)]


def _set_cookie(response: Response, value: str) -> None:
    response.set_cookie(COOKIE, value, max_age=settings.refresh_token_days * 86400, path=COOKIE_PATH, httponly=True,
                        secure=settings.cookie_secure, samesite="strict")


def _web_client(x_satrika_client: Annotated[str | None, Header()] = None) -> None:
    """The refresh cookie is the only credential a browser sends by itself. Requiring a custom header means
    another site can't trigger these calls without a CORS preflight, which is refused."""
    if x_satrika_client != "web":
        raise forbidden("This request did not come from the Satrika app.")


def _token_body(session: m.AuthSession) -> dict[str, Any]:
    token, seconds = issue_access_token(session.user_id, session.id)
    return {"access_token": token, "token_type": "bearer", "expires_in": seconds}


@router.post("/auth/register", tags=["Authentication"], status_code=202)
def register(body: Registration, request: Request) -> dict[str, str]:
    service.register_school(body, client_ip(request))
    return {"message": "Check your email for a link to confirm your address."}


@router.post("/auth/login", tags=["Authentication"])
def login(body: SignIn, request: Request, response: Response) -> dict[str, Any]:
    session, cookie = service.sign_in(body.identifier, body.password, client_ip(request), request.headers.get("user-agent", ""))
    _set_cookie(response, cookie)
    return _token_body(session)


@router.post("/auth/refresh", tags=["Authentication"])
def refresh(request: Request, response: Response, satrika_session: Annotated[str | None, Cookie()] = None,
            x_satrika_client: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    _web_client(x_satrika_client)
    if not satrika_session:
        raise AppError(401, "unauthenticated", "Sign in to continue.")
    session, cookie = service.rotate(satrika_session, client_ip(request))
    if cookie:
        _set_cookie(response, cookie)
    return _token_body(session)


@router.post("/auth/logout", tags=["Authentication"], status_code=204)
def logout(response: Response, satrika_session: Annotated[str | None, Cookie()] = None,
           x_satrika_client: Annotated[str | None, Header()] = None) -> None:
    _web_client(x_satrika_client)
    if satrika_session:
        session_id, secret = service._split(satrika_session)
        with platform_session() as db:
            session = db.get(m.AuthSession, session_id)
            if session and service.same(service.digest(secret), session.refresh_hash):
                service.revoke_sessions(db, session.user_id, "signed_out", only=session.id)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.post("/auth/verify-email", tags=["Authentication"], status_code=204)
def verify_email(body: Token) -> None:
    service.verify_email(body.token)


@router.post("/auth/resend-verification", tags=["Authentication"], status_code=202)
def resend(body: Email, request: Request) -> dict[str, str]:
    cache.limit("resend", client_ip(request), 5, 3600)
    with platform_session() as db:
        user = service.find_user(db, body.email)
        if user and user.email_verified_at is None and user.password_hash:
            token = service.issue_token(db, user, "verify_email", 48)
            service.mail_link(db, user, "Confirm your email for Satrika", "Confirm your email to continue:",
                              f"/verify-email?token={token}", "The link works for 48 hours.")
    return {"message": "If the address is waiting for confirmation, a new link is on its way."}


@router.post("/auth/forgot-password", tags=["Authentication"], status_code=202)
def forgot(body: Email, request: Request) -> dict[str, str]:
    cache.limit("forgot", client_ip(request), 5, 3600)
    with platform_session() as db:
        user = service.find_user(db, body.email)
        if user and user.status == "active":
            token = service.issue_token(db, user, "reset_password", 1)
            service.mail_link(db, user, "Reset your Satrika password", "Choose a new password here:",
                              f"/reset-password?token={token}", "The link works for one hour. If you didn't ask for it, ignore this email.")
    return {"message": "If that address has an account, a reset link is on its way."}


@router.post("/auth/reset-password", tags=["Authentication"], status_code=204)
def reset(body: TokenPassword) -> None:
    with platform_session() as db:
        _, user = service.use_token(db, body.token, "reset_password")
        check_password_strength(body.password, user.email, user.full_name)
        user.password_hash, user.must_change_password = hash_password(body.password), False
        user.email_verified_at = user.email_verified_at or service.now()
        service.revoke_sessions(db, user.id, "password_reset")
        audit(db, None, "auth.password_reset", "users", user.id, summary="Password reset by email link")


@router.get("/auth/invite", tags=["Authentication"])
def read_invite(token: Annotated[str, Query(min_length=20, max_length=200)]) -> dict[str, Any]:
    with platform_session() as db:
        row = db.scalars(select(m.AuthToken).where(m.AuthToken.token_hash == service.digest(token), m.AuthToken.kind == "invite")).first()
        if row is None or row.used_at or row.expires_at < service.now():
            raise AppError(410, "link_expired", "This invitation has expired or was already used. Ask the school to invite you again.")
        user = db.get_one(m.User, row.user_id)
        membership = db.get_one(m.Membership, row.membership_id)
        from app.modules.tenancy.models import Tenant

        return {"name": user.full_name, "email": user.email, "school": db.get_one(Tenant, membership.tenant_id).name}


@router.post("/auth/accept-invite", tags=["Authentication"])
def accept_invite(body: TokenPassword, request: Request, response: Response) -> dict[str, Any]:
    with platform_session() as db:
        row, user = service.use_token(db, body.token, "invite")
        check_password_strength(body.password, user.email, user.full_name)
        user.password_hash, user.status, user.email_verified_at = hash_password(body.password), "active", service.now()
        for membership in db.scalars(select(m.Membership).where(m.Membership.user_id == user.id, m.Membership.status == "invited")):
            membership.status = "active"
        session, cookie = service.open_session(db, user, client_ip(request), request.headers.get("user-agent", ""), row.membership_id)
    _set_cookie(response, cookie)
    return _token_body(session)


@router.post("/auth/change-password", tags=["Authentication"], status_code=204)
def change_password(body: PasswordChange, ctx: User) -> None:
    cache.limit("change-password", str(ctx.user_id), 10, 900)
    with platform_session() as db:
        user = db.get_one(m.User, ctx.user_id)
        if not verify_password(user.password_hash, body.current):
            raise invalid("Your current password is not correct.", current="Not correct.")
        if body.current == body.password:
            raise invalid("Choose a password you haven't used here.", password="Same as the current one.")  # noqa: S106
        check_password_strength(body.password, user.email, user.full_name)
        user.password_hash, user.must_change_password = hash_password(body.password), False
        service.revoke_sessions(db, user.id, "password_changed", keep=ctx.session_id)
        audit(db, ctx, "auth.password_change", "users", user.id, summary="Changed own password")
    cache.forget(f"ctx:{ctx.session_id}")


@router.get("/auth/sessions", tags=["Authentication"])
def sessions(ctx: User) -> list[dict[str, Any]]:
    with platform_session() as db:
        rows = db.scalars(select(m.AuthSession).where(m.AuthSession.user_id == ctx.user_id, m.AuthSession.revoked_at.is_(None),
                                                      m.AuthSession.expires_at > service.now()).order_by(m.AuthSession.last_used_at.desc()))
        return [{"id": s.id, "device": s.user_agent, "ip": s.ip, "last_used_at": s.last_used_at, "current": s.id == ctx.session_id} for s in rows]


@router.delete("/auth/sessions/{session_id}", tags=["Authentication"], status_code=204)
def end_session(session_id: uuid.UUID, ctx: User) -> None:
    with platform_session() as db:
        if not service.revoke_sessions(db, ctx.user_id, "ended_by_user", only=session_id):
            raise not_found("Session")


@router.post("/auth/switch/{membership_id}", tags=["Authentication"], status_code=204)
def switch_school(membership_id: uuid.UUID, ctx: User) -> None:
    """Move this session to another school the person belongs to."""
    with platform_session() as db:
        if membership_id not in {row["id"] for row in service.memberships_of(db, ctx.user_id)}:
            raise not_found("School")
        db.get_one(m.AuthSession, ctx.session_id).membership_id = membership_id
    cache.forget(f"ctx:{ctx.session_id}")


@router.get("/auth/me", tags=["Authentication"])
def me(ctx: User) -> dict[str, Any]:
    from app.modules.academics.models import AcademicYear
    from app.modules.communication.models import Notification
    from app.modules.platform.service import subscription_of
    from app.modules.portal.service import children_of
    from app.modules.tenancy.models import Tenant

    with platform_session() as db:
        body: dict[str, Any] = {
            "user": {"id": ctx.user_id, "name": ctx.name, "email": ctx.email, "platform_role": ctx.platform_role,
                     "must_change_password": ctx.must_change_password},
            "memberships": service.memberships_of(db, ctx.user_id), "membership_id": ctx.membership_id, "portal": ctx.portal,
            "roles": ctx.roles, "scope": ctx.scope, "permissions": sorted(ctx.permissions), "features": sorted(ctx.features),
            "employee_id": ctx.employee_id, "student_id": ctx.student_id, "guardian_id": ctx.guardian_id,
        }
        if ctx.tenant_id:
            tenant = db.get_one(Tenant, ctx.tenant_id)
            body["school"] = {k: getattr(tenant, k) for k in ("id", "name", "slug", "status", "city", "state", "board_code", "brand_color", "logo_file_id")}
            body["school"]["setup_complete"] = bool(tenant.onboarding.get("completed_at"))
            if found := subscription_of(db, tenant.id):
                body["subscription"] = {"plan": found[1].name, "status": found[0].status, "period_end": found[0].period_end}
    if ctx.tenant_id:
        with tenant_session(ctx.tenant_id) as db:
            year = db.scalars(select(AcademicYear).where(AcademicYear.is_current)).first()
            body["year"] = {"id": year.id, "name": year.name, "starts_on": year.starts_on, "ends_on": year.ends_on} if year else None
            body["unread"] = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == ctx.user_id, Notification.read_at.is_(None)))
            body["children"] = children_of(db, ctx) if ctx.guardian_id else []
    return body


# Accounts and roles in the school -------------------------------------------------------------------------

class Invitation(Body):
    name: Text
    email: EmailStr
    role_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=10)]
    person: Literal["employee", "guardian", "student"] | None = None
    person_id: uuid.UUID | None = None


class RoleSet(Body):
    role_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=10)]


class Access(Body):
    active: bool


class PersonLogin(Body):
    person: Literal["guardian", "student"]
    person_id: uuid.UUID


class RoleBody(Body):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    description: Annotated[str, Field(max_length=240)] = ""
    portal: str = "staff"
    scope: Literal["school", "assigned"] = "school"
    permissions: list[str]


@router.get("/users", tags=["Users and roles"], dependencies=[require("users.read")])
def users(db: Db, q: str = "", role_id: uuid.UUID | None = None, status: str | None = None,
          page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 25) -> dict[str, Any]:
    query = select(m.Membership.id, m.Membership.status, m.User.id.label("user_id"), m.User.full_name, m.User.email, m.User.username,
                   m.User.last_login_at).join(m.User, m.User.id == m.Membership.user_id)
    if q.strip():
        needle = f"%{q.strip()}%"
        query = query.where(or_(m.User.full_name.ilike(needle), m.User.email.ilike(needle), m.User.username.ilike(needle)))
    if role_id:
        query = query.where(m.Membership.id.in_(select(m.MembershipRole.membership_id).where(m.MembershipRole.role_id == role_id)))
    if status:
        query = query.where(m.Membership.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = [dict(r._mapping) for r in db.execute(query.order_by(m.User.full_name).limit(page_size).offset((page - 1) * page_size))]
    held: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for membership_id, rid, name in db.execute(select(m.MembershipRole.membership_id, m.Role.id, m.Role.name)
                                               .join(m.Role, m.Role.id == m.MembershipRole.role_id)
                                               .where(m.MembershipRole.membership_id.in_([r["id"] for r in rows]))):
        held.setdefault(membership_id, []).append({"id": rid, "name": name})
    for row in rows:
        row["roles"] = held.get(row["id"], [])
    return page_body(rows, total, page, page_size)


@router.post("/users/invite", tags=["Users and roles"], status_code=201, dependencies=[require("users.write")])
def invite(body: Invitation, ctx: Member) -> dict[str, Any]:
    return service.invite(ctx, name=body.name, email=body.email, role_ids=body.role_ids, person=body.person, person_id=body.person_id)


@router.post("/users/login", tags=["Users and roles"], status_code=201, dependencies=[require("users.write")])
def person_login(body: PersonLogin, ctx: Member) -> dict[str, str]:
    """Create or reset a username and one-time password. It is shown once and never stored in readable form."""
    return service.create_login(ctx, body.person, body.person_id)


@router.put("/users/{membership_id}/roles", tags=["Users and roles"], status_code=204, dependencies=[require("users.write")])
def set_roles(membership_id: uuid.UUID, body: RoleSet, ctx: Member) -> None:
    service.set_roles(ctx, membership_id, body.role_ids)


@router.put("/users/{membership_id}/access", tags=["Users and roles"], status_code=204, dependencies=[require("users.write")])
def set_access(membership_id: uuid.UUID, body: Access, ctx: Member) -> None:
    service.set_access(ctx, membership_id, body.active)


@router.get("/roles", tags=["Users and roles"], dependencies=[require("roles.read", "users.read")])
def roles(db: Db) -> list[dict[str, Any]]:
    permissions: dict[uuid.UUID, list[str]] = {}
    for role_id, permission in db.execute(select(m.RolePermission.role_id, m.RolePermission.permission)):
        permissions.setdefault(role_id, []).append(permission)
    people = dict(db.execute(select(m.MembershipRole.role_id, func.count(m.MembershipRole.id)).group_by(m.MembershipRole.role_id)).tuples().all())
    return [row_dict(r) | {"permissions": sorted(permissions.get(r.id, [])), "people": people.get(r.id, 0)}
            for r in db.scalars(select(m.Role).order_by(m.Role.is_system.desc(), m.Role.name))]


@router.get("/roles/catalogue", tags=["Users and roles"], dependencies=[require("roles.read")])
def catalogue(ctx: Member) -> dict[str, Any]:
    return {"portals": [p for p in PORTALS if p not in ("student", "parent")], "confidential": sorted(CONFIDENTIAL), "modules": [
        {"key": key, "label": label, "feature": feature, "feature_label": FEATURES.get(feature or ""),
         "available": feature is None or feature in ctx.features,
         "actions": [{"permission": f"{key}.{a}", "label": text} for a, text in actions.items()]}
        for key, (label, feature, actions) in MODULES.items()]}


def _check_role(body: RoleBody) -> None:
    if unknown := set(body.permissions) - ALL_PERMISSIONS:
        raise invalid("Unknown permission.", permissions=", ".join(sorted(unknown)))
    if body.portal not in PORTALS or body.portal in ("student", "parent"):
        raise invalid("Choose a home page from the list.", portal="Not valid.")


def _write_permissions(db: Db, role: m.Role, permissions: list[str]) -> None:
    db.execute(delete(m.RolePermission).where(m.RolePermission.role_id == role.id))
    db.add_all(m.RolePermission(role_id=role.id, permission=p) for p in sorted(set(permissions)))
    db.flush()


@router.post("/roles", tags=["Users and roles"], status_code=201, dependencies=[require("roles.write")])
def create_role(body: RoleBody, db: Db, ctx: Member) -> dict[str, Any]:
    _check_role(body)
    code = f"custom_{uuid.uuid4().hex[:10]}"
    role = m.Role(code=code, name=body.name, description=body.description, portal=body.portal, scope=body.scope)
    db.add(role)
    db.flush()
    _write_permissions(db, role, body.permissions)
    audit(db, ctx, "role.create", "roles", role.id, summary=f"Created role {role.name}", changes={"permissions": [None, sorted(body.permissions)]})
    return row_dict(role) | {"permissions": sorted(set(body.permissions))}


@router.put("/roles/{role_id}", tags=["Users and roles"], dependencies=[require("roles.write")])
def update_role(role_id: uuid.UUID, body: RoleBody, db: Db, ctx: Member) -> dict[str, Any]:
    _check_role(body)
    role = db.scalars(select(m.Role).where(m.Role.id == role_id).with_for_update()).first()
    if role is None:
        raise not_found("Role")
    if role.scope == "family":
        raise conflict("The student and parent roles can't be changed.")
    if role.code == "school_admin" and not {"users.write", "roles.write", "school.write"} <= set(body.permissions):
        raise conflict("Administrators must keep access to users, roles and settings.")
    before = set(db.scalars(select(m.RolePermission.permission).where(m.RolePermission.role_id == role.id)))
    role.name, role.description, role.portal, role.scope = body.name, body.description, body.portal, body.scope
    _write_permissions(db, role, body.permissions)
    after = set(body.permissions)
    audit(db, ctx, "role.update", "roles", role.id, summary=f"Changed role {role.name}",
          changes={"added": [None, sorted(after - before)], "removed": [sorted(before - after), None]})
    after_commit(db, lambda: cache.bump_tenant(ctx.tenant))
    return row_dict(role) | {"permissions": sorted(after)}


@router.delete("/roles/{role_id}", tags=["Users and roles"], status_code=204, dependencies=[require("roles.write")])
def delete_role(role_id: uuid.UUID, db: Db, ctx: Member) -> None:
    role = db.get(m.Role, role_id)
    if role is None:
        raise not_found("Role")
    if role.is_system:
        raise conflict("Built-in roles can't be deleted. Change their permissions instead.")
    if db.scalar(select(func.count(m.MembershipRole.id)).where(m.MembershipRole.role_id == role.id)):
        raise conflict("Move the people in this role to another role first.")
    audit(db, ctx, "role.delete", "roles", role.id, summary=f"Deleted role {role.name}")
    db.delete(role)


@router.get("/audit", tags=["Users and roles"], dependencies=[require("audit.read")])
def audit_log(db: Db, q: str = "", action: str = "", entity: str = "", entity_id: uuid.UUID | None = None,
              page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 50) -> dict[str, Any]:
    query = select(m.AuditLog)
    if q.strip():
        query = query.where(or_(m.AuditLog.summary.ilike(f"%{q.strip()}%"), m.AuditLog.actor.ilike(f"%{q.strip()}%")))
    for column, value in ((m.AuditLog.entity, entity), (m.AuditLog.entity_id, entity_id)):
        if value:
            query = query.where(column == value)
    if action:
        query = query.where(m.AuditLog.action.like(f"{action}%"))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(m.AuditLog.created_at.desc()).limit(page_size).offset((page - 1) * page_size))
    return page_body([row_dict(r) for r in rows], total, page, page_size)


__all__ = ["Ctx", "router"]
