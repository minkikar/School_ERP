import re
import secrets
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core import cache
from app.core.audit import audit
from app.core.config import settings
from app.core.context import Ctx
from app.core.db import after_commit, platform_session
from app.core.errors import AppError, conflict, forbidden, invalid, not_found
from app.core.permissions import ROLE_TEMPLATES
from app.core.security import check_password_strength, digest, hash_password, new_token, same, verify_password
from app.modules.identity.models import AuthSession, AuthToken, Membership, MembershipRole, Role, RolePermission, User
from app.modules.tenancy.models import Campus, Tenant

RACE_SECONDS = 20  # two browser tabs may refresh at the same moment
WRONG = AppError(401, "wrong_credentials", "That sign-in ID and password don't match.")


def now() -> datetime:
    return datetime.now(UTC)


def find_user(db: Session, identifier: str) -> User | None:
    value = identifier.strip().lower()
    user = db.scalars(select(User).where(or_(func.lower(User.email) == value, User.username == value))).first()
    if user is None and re.fullmatch(r"\+?[\d \-]{8,17}", value):
        matches = db.scalars(select(User).where(User.phone == value).limit(2)).all()
        user = matches[0] if len(matches) == 1 else None
    return user


def memberships_of(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(select(Membership, Tenant).join(Tenant, Tenant.id == Membership.tenant_id)
                      .where(Membership.user_id == user_id, Membership.status == "active").order_by(Tenant.name)).all()
    roles: dict[uuid.UUID, list[str]] = {}
    for membership_id, name in db.execute(select(MembershipRole.membership_id, Role.name).join(Role, Role.id == MembershipRole.role_id)
                                          .where(MembershipRole.membership_id.in_([m.id for m, _ in rows]))):
        roles.setdefault(membership_id, []).append(name)
    return [{"id": m.id, "school": t.name, "city": t.city, "status": t.status, "roles": sorted(roles.get(m.id, []))} for m, t in rows]


def open_session(db: Session, user: User, ip: str, agent: str, membership_id: uuid.UUID | None = None) -> tuple[AuthSession, str]:
    if membership_id is None:
        last = db.scalar(select(AuthSession.membership_id).where(AuthSession.user_id == user.id, AuthSession.membership_id.is_not(None))
                         .order_by(AuthSession.created_at.desc()).limit(1))
        # Back to the school they last worked in. The first time, the one they joined first.
        available = list(db.scalars(select(Membership.id).where(Membership.user_id == user.id, Membership.status == "active").order_by(Membership.created_at, Membership.id)))
        membership_id = last if last in available else (available[0] if available else None)
    secret = new_token()
    session = AuthSession(user_id=user.id, membership_id=membership_id, refresh_hash=digest(secret), last_used_at=now(),
                          expires_at=now() + timedelta(days=settings.refresh_token_days), ip=ip, user_agent=agent[:300])
    user.last_login_at = now()
    db.add(session)
    db.flush()
    return session, f"{session.id}.{secret}"


def sign_in(identifier: str, password: str, ip: str, agent: str) -> tuple[AuthSession, str]:
    subject = identifier.strip().lower()[:200]
    cache.limit("login-ip", ip, 60, 900)
    cache.limit("login-user", subject, 8, 900)
    with platform_session() as db:
        user = find_user(db, identifier)
        matches = verify_password(user.password_hash if user else None, password)
        if user is None or not matches or user.status != "active":
            audit(db, None, "auth.failed", "users", user.id if user else None, summary="Failed sign-in")
            db.commit()
            raise WRONG
        if user.email and user.email_verified_at is None:
            raise AppError(403, "email_unverified", "Verify your email address first. We can send the link again.")
        session, cookie = open_session(db, user, ip, agent)
    cache.reset_limit("login-user", subject)
    return session, cookie


def _split(cookie: str) -> tuple[uuid.UUID, str]:
    session_id, _, secret = cookie.partition(".")
    try:
        return uuid.UUID(session_id), secret
    except ValueError as exc:
        raise AppError(401, "unauthenticated", "Sign in to continue.") from exc


def rotate(cookie: str, ip: str) -> tuple[AuthSession, str | None]:
    """Swap the refresh token. A token used twice means it was copied, so the session is closed."""
    session_id, secret = _split(cookie)
    ended = AppError(401, "unauthenticated", "Your session has ended. Sign in again.")
    with platform_session() as db:
        session = db.scalars(select(AuthSession).where(AuthSession.id == session_id).with_for_update()).first()
        if session is None or session.revoked_at or session.expires_at < now():
            raise ended
        presented = digest(secret)
        if same(presented, session.refresh_hash):
            fresh = new_token()
            session.previous_hash, session.refresh_hash = session.refresh_hash, digest(fresh)
            session.rotated_at = session.last_used_at = now()
            session.expires_at, session.ip = now() + timedelta(days=settings.refresh_token_days), ip
            return session, f"{session.id}.{fresh}"
        if session.previous_hash and same(presented, session.previous_hash):
            if session.rotated_at and now() - session.rotated_at < timedelta(seconds=RACE_SECONDS):
                return session, None
            session.revoked_at, session.revoke_reason = now(), "token_reuse"
            audit(db, None, "auth.token_reuse", "auth_sessions", session.id, summary="Session closed: a sign-in token was reused")
            db.commit()
            cache.forget(f"ctx:{session.id}")
        raise ended


def revoke_sessions(db: Session, user_id: uuid.UUID, reason: str, *, keep: uuid.UUID | None = None, only: uuid.UUID | None = None) -> int:
    query = select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if only:
        query = query.where(AuthSession.id == only)
    closed = [s for s in db.scalars(query) if s.id != keep]
    for session in closed:
        session.revoked_at, session.revoke_reason = now(), reason
    after_commit(db, lambda: cache.forget(*(f"ctx:{s.id}" for s in closed)))
    return len(closed)


def issue_token(db: Session, user: User, kind: str, hours: int, membership_id: uuid.UUID | None = None) -> str:
    db.execute(update(AuthToken).where(AuthToken.user_id == user.id, AuthToken.kind == kind, AuthToken.used_at.is_(None),
                                       AuthToken.membership_id == membership_id if membership_id else AuthToken.membership_id.is_(None))
               .values(used_at=now()))
    token = new_token()
    db.add(AuthToken(user_id=user.id, kind=kind, token_hash=digest(token), membership_id=membership_id,
                     expires_at=now() + timedelta(hours=hours)))
    return token


def use_token(db: Session, token: str, kind: str) -> tuple[AuthToken, User]:
    row = db.scalars(select(AuthToken).where(AuthToken.token_hash == digest(token), AuthToken.kind == kind).with_for_update()).first()
    if row is None or row.used_at or row.expires_at < now():
        raise AppError(410, "link_expired", "This link has expired or was already used. Ask for a new one.")
    row.used_at = now()
    return row, db.get_one(User, row.user_id)


def send_mail(db: Session, recipient: str, subject: str, body: str) -> None:
    from app import jobs

    after_commit(db, lambda: jobs.send_email.send(recipient, subject, body))


def mail_link(db: Session, user: User, subject: str, intro: str, path: str, note: str) -> None:
    if user.email:
        send_mail(db, user.email, subject, f"Hello {user.full_name},\n\n{intro}\n\n{settings.public_url}{path}\n\n{note}\n\nSatrika")


# Schools ------------------------------------------------------------------------------------------------

def unique_slug(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "school"
    taken = set(db.scalars(select(Tenant.slug).where(Tenant.slug.like(f"{base}%"))))
    return base if base not in taken else next(f"{base}-{n}" for n in range(2, 10_000) if f"{base}-{n}" not in taken)


def create_roles(db: Session, tenant_id: uuid.UUID) -> dict[str, Role]:
    roles = {code: Role(tenant_id=tenant_id, code=code, name=t.name, description=t.description, portal=t.portal, scope=t.scope,
                        is_system=True) for code, t in ROLE_TEMPLATES.items()}
    db.add_all(roles.values())
    db.flush()
    db.add_all(RolePermission(tenant_id=tenant_id, role_id=roles[code].id, permission=p)
               for code, t in ROLE_TEMPLATES.items() for p in sorted(t.permissions))
    db.flush()
    return roles


def create_school(db: Session, *, name: str, email: str, phone: str | None, city: str, state: str, board_code: str | None,
                  status: str = "pending") -> tuple[Tenant, dict[str, Role]]:
    tenant = Tenant(name=name, slug=unique_slug(db, name), email=email.lower(), phone=phone, city=city, state=state,
                    board_code=board_code, status=status)
    db.add(tenant)
    db.flush()
    roles = create_roles(db, tenant.id)
    db.add(Campus(tenant_id=tenant.id, name="Main campus", code="MAIN", is_main=True))
    return tenant, roles


def add_membership(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, role_ids: Iterable[uuid.UUID], status: str = "active") -> Membership:
    membership = db.scalars(select(Membership).where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)).first()
    if membership is None:
        membership = Membership(tenant_id=tenant_id, user_id=user_id, status=status)
        db.add(membership)
        db.flush()
    held = set(db.scalars(select(MembershipRole.role_id).where(MembershipRole.membership_id == membership.id)))
    db.add_all(MembershipRole(tenant_id=tenant_id, membership_id=membership.id, role_id=r) for r in set(role_ids) - held)
    db.flush()
    return membership


def register_school(data: Any, ip: str) -> None:
    """Always gives the same answer, so the form can't be used to find out who has an account."""
    cache.limit("register", ip, 5, 3600)
    check_password_strength(data.password, data.email, data.your_name)
    with platform_session() as db:
        existing = find_user(db, data.email)
        if existing:
            mail_link(db, existing, "You already have a Satrika account",
                      "Someone, probably you, tried to register a school with this address. Sign in, or reset your password here:",
                      "/forgot-password", "If this wasn't you, you can ignore this email.")
            return
        user = User(full_name=data.your_name, email=data.email.lower(), phone=data.phone, password_hash=hash_password(data.password))
        db.add(user)
        db.flush()
        tenant, roles = create_school(db, name=data.school_name, email=data.email, phone=data.phone, city=data.city,
                                      state=data.state, board_code=data.board_code)
        add_membership(db, tenant.id, user.id, [roles["school_admin"].id])
        token = issue_token(db, user, "verify_email", 48)
        mail_link(db, user, "Confirm your email for Satrika", f"Confirm your email to start setting up {tenant.name}:",
                  f"/verify-email?token={token}", "The link works for 48 hours.")
        audit(db, None, "school.register", "tenants", tenant.id, tenant_id=tenant.id, summary=f"{tenant.name} registered")


def verify_email(token: str) -> None:
    from app.modules.platform.service import start_trial

    with platform_session() as db:
        _, user = use_token(db, token, "verify_email")
        user.email_verified_at = user.email_verified_at or now()
        for tenant in db.scalars(select(Tenant).join(Membership, Membership.tenant_id == Tenant.id)
                                 .where(Membership.user_id == user.id, Tenant.status == "pending")):
            tenant.status = "active"
            start_trial(db, tenant.id)
            cache.bump_tenant(tenant.id)


# Accounts inside a school --------------------------------------------------------------------------------

def check_grantable(db: Session, ctx: Ctx, role_ids: list[uuid.UUID]) -> list[Role]:
    roles = list(db.scalars(select(Role).where(Role.tenant_id == ctx.tenant, Role.id.in_(role_ids))))
    if len(roles) != len(set(role_ids)):
        raise invalid("Choose a role from the list.", role_ids="Not found.")
    if not ctx.can("roles.write"):
        granted = set(db.scalars(select(RolePermission.permission).where(RolePermission.role_id.in_(role_ids))))
        if granted - ctx.permissions:
            raise forbidden("You can't give someone more access than you have.")
    return roles


def invite(ctx: Ctx, *, name: str, email: str, role_ids: list[uuid.UUID], person: str | None = None,
           person_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Add someone to the school by email and link them to their staff, guardian or student record."""
    with platform_session(ctx.tenant) as db:
        roles = check_grantable(db, ctx, role_ids)
        user = find_user(db, email)
        is_new = user is None
        if user is None:
            user = User(full_name=name, email=email.lower(), status="invited")
            db.add(user)
            db.flush()
        membership = db.scalars(select(Membership).where(Membership.tenant_id == ctx.tenant, Membership.user_id == user.id)).first()
        if membership and membership.status == "active" and person is None:
            raise conflict("This person already has access to the school.")
        # Someone with a working account joins straight away; a new person sets a password first.
        membership = add_membership(db, ctx.tenant, user.id, [r.id for r in roles], "invited" if user.status == "invited" else "active")
        if person and person_id:
            link_person(db, ctx.tenant, person, person_id, user.id)
        if user.status == "invited":
            token = issue_token(db, user, "invite", settings.invite_days * 24, membership.id)
            mail_link(db, user, f"{ctx.tenant_name} invited you to Satrika",
                      f"{ctx.name} added you to {ctx.tenant_name}. Choose a password to get started:", f"/accept-invite?token={token}",
                      f"The link works for {settings.invite_days} days.")
        else:
            mail_link(db, user, f"You now have access to {ctx.tenant_name}", f"{ctx.name} added you to {ctx.tenant_name}. Sign in as usual:",
                      "/login", "Use the school switcher at the top of the menu.")
        audit(db, ctx, "user.invite", "users", user.id, summary=f"Invited {name} as {', '.join(r.name for r in roles)}")
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))
        return {"user_id": user.id, "status": membership.status, "is_new": is_new}


def link_person(db: Session, tenant_id: uuid.UUID, person: str, person_id: uuid.UUID, user_id: uuid.UUID) -> Any:
    from app.modules.people.models import Employee, Guardian, Student

    model: Any = {"employee": Employee, "guardian": Guardian, "student": Student}[person]
    record = db.scalars(select(model).where(model.id == person_id, model.tenant_id == tenant_id)).first()
    if record is None:
        raise not_found(person.capitalize())
    if record.user_id and record.user_id != user_id:
        raise conflict("This person already has a different account.")
    record.user_id = user_id
    return record


def create_login(ctx: Ctx, person: str, person_id: uuid.UUID) -> dict[str, str]:
    """A username and one-time password, for students and for families without email."""
    from app.modules.people.models import Employee, Guardian, Student

    with platform_session(ctx.tenant) as db:
        model: Any = {"employee": Employee, "guardian": Guardian, "student": Student}[person]
        record = db.scalars(select(model).where(model.id == person_id, model.tenant_id == ctx.tenant, model.deleted_at.is_(None))
                            .with_for_update()).first()
        if record is None:
            raise not_found(person.capitalize())
        password = f"{secrets.choice(['Mango', 'Banyan', 'Lotus', 'Monsoon', 'Marigold', 'Tabla', 'Kite'])}-{secrets.randbelow(900_000) + 100_000}"
        slug = db.scalar(select(Tenant.slug).where(Tenant.id == ctx.tenant))
        if record.user_id:
            user = db.get_one(User, record.user_id)
            others = db.scalar(select(func.count(Membership.id)).where(Membership.user_id == user.id, Membership.tenant_id != ctx.tenant))
            if user.email or others or user.platform_role:
                raise conflict("This person signs in with email. Ask them to use “Forgot password”.")
            revoke_sessions(db, user.id, "password_reset")
        else:
            stem = {"student": getattr(record, "admission_no", ""), "employee": getattr(record, "employee_no", ""),
                    "guardian": f"p-{str(record.id)[-6:]}"}[person].lower().replace(" ", "")
            user = User(full_name=record.full_name, username=f"{stem}@{slug}", phone=record.phone)
            db.add(user)
            db.flush()
            record.user_id = user.id
            role = db.scalars(select(Role).where(Role.tenant_id == ctx.tenant, Role.code == {"guardian": "parent"}.get(person, person))).first()
            if role is None:
                raise conflict("Staff accounts need a role. Use “Invite” instead.")
            add_membership(db, ctx.tenant, user.id, [role.id])
        user.password_hash, user.must_change_password, user.status = hash_password(password), True, "active"
        audit(db, ctx, "user.create_login", "users", user.id, summary=f"Created sign-in for {record.full_name}")
        return {"username": user.username or "", "password": password}


def set_roles(ctx: Ctx, membership_id: uuid.UUID, role_ids: list[uuid.UUID]) -> None:
    with platform_session(ctx.tenant) as db:
        membership = db.scalars(select(Membership).where(Membership.id == membership_id, Membership.tenant_id == ctx.tenant).with_for_update()).first()
        if membership is None:
            raise not_found("Account")
        roles = check_grantable(db, ctx, role_ids)
        if membership.id == ctx.membership_id and "school_admin" not in {r.code for r in roles}:
            keeps = set(db.scalars(select(RolePermission.permission).where(RolePermission.role_id.in_(role_ids))))
            if "users.write" not in keeps:
                raise conflict("You can't remove your own administrator access. Ask another administrator.")
        db.execute(delete(MembershipRole).where(MembershipRole.membership_id == membership.id))
        db.add_all(MembershipRole(tenant_id=ctx.tenant, membership_id=membership.id, role_id=r.id) for r in roles)
        audit(db, ctx, "user.roles", "memberships", membership.id, summary=f"Roles set to {', '.join(r.name for r in roles)}")
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))


def set_access(ctx: Ctx, membership_id: uuid.UUID, active: bool) -> None:
    with platform_session(ctx.tenant) as db:
        membership = db.scalars(select(Membership).where(Membership.id == membership_id, Membership.tenant_id == ctx.tenant)).first()
        if membership is None:
            raise not_found("Account")
        if membership.id == ctx.membership_id:
            raise conflict("You can't suspend your own access.")
        membership.status = "active" if active else "suspended"
        audit(db, ctx, "user.access", "memberships", membership.id, summary="Access restored" if active else "Access suspended")
        after_commit(db, lambda: cache.bump_tenant(ctx.tenant))
