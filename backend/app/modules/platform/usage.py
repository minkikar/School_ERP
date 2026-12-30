from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.db import platform_session
from app.modules.identity.models import AuthSession, Membership
from app.modules.people.models import Employee, Student
from app.modules.platform.models import UsageSnapshot
from app.modules.tenancy.models import FileObject, Tenant


def snapshot(today: date) -> int:
    """One row per school per day, for usage charts and limits."""
    with platform_session() as db:
        students = dict(db.execute(select(Student.tenant_id, func.count()).where(Student.status == "active", Student.deleted_at.is_(None)).group_by(Student.tenant_id)).tuples().all())
        staff = dict(db.execute(select(Employee.tenant_id, func.count()).where(Employee.status != "left", Employee.deleted_at.is_(None)).group_by(Employee.tenant_id)).tuples().all())
        storage = dict(db.execute(select(FileObject.tenant_id, func.sum(FileObject.size)).group_by(FileObject.tenant_id)).tuples().all())
        active = dict(db.execute(select(Membership.tenant_id, func.count(func.distinct(AuthSession.user_id))).join(AuthSession, AuthSession.membership_id == Membership.id).where(
            AuthSession.last_used_at >= datetime.now(UTC) - timedelta(days=30)).group_by(Membership.tenant_id)).tuples().all())
        count = 0
        for tenant_id in db.scalars(select(Tenant.id).where(Tenant.status.in_(("active", "suspended")))):
            values = {"students": students.get(tenant_id, 0), "staff": staff.get(tenant_id, 0), "active_users": active.get(tenant_id, 0), "storage_bytes": int(storage.get(tenant_id) or 0)}
            db.execute(insert(UsageSnapshot).values(id=UsageSnapshot().id, tenant_id=tenant_id, day=today, **values).on_conflict_do_update(index_elements=["tenant_id", "day"], set_=values))
            count += 1
        return count
