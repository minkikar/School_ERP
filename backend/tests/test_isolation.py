"""One school must never see, change or refer to another school's records."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.crud import RESOURCES
from app.core.db import app_engine, tenant_session
from app.core.model import tenant_tables
from app.models import metadata
from app.modules.academics.models import Section
from app.modules.people.models import Enrolment, Student
from tests.world import TODAY, fill_registers


def test_every_school_table_has_a_policy():
    with app_engine.connect() as db:
        secured = set(db.scalars(text("SELECT tablename FROM pg_policies WHERE policyname = 'school_isolation'")))
        enabled = set(db.scalars(text("SELECT relname FROM pg_class WHERE relrowsecurity")))
    owned = {t.name for t in metadata.tables.values() if "tenant_id" in t.c}
    assert owned - secured == set()
    assert owned - enabled == set()
    assert {"users", "tenants"} <= secured


def test_references_between_school_tables_include_the_school():
    owned = tenant_tables(metadata)
    for name in owned:
        for constraint in metadata.tables[name].foreign_key_constraints:
            if constraint.referred_table.name in owned:
                assert "tenant_id" in constraint.column_keys, f"{constraint.name} could cross schools"


def test_no_scope_means_no_rows(school):
    with app_engine.connect() as db:
        for table in ("students", "payments", "memberships", "audit_logs", "users", "tenants"):
            columns = "id" if table == "users" else "*"
            assert db.execute(text(f"SELECT {columns} FROM {table}")).all() == [], table


def test_scope_does_not_survive_the_transaction(school):
    """The same pooled connection must be clean for the next request."""
    with app_engine.connect() as db:
        with db.begin():
            db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(school.id)})
            assert db.scalar(text("SELECT count(*) FROM students")) > 0
        with db.begin():
            assert db.scalar(text("SELECT count(*) FROM students")) == 0


def test_sql_cannot_read_or_write_across_schools(school, other):
    with tenant_session(school.id) as db:
        assert db.scalars(select(Student).where(Student.id == other.students[0])).all() == []
        assert db.execute(text("UPDATE students SET full_name = 'x' WHERE id = :i"), {"i": other.students[0]}).rowcount == 0
        assert db.execute(text("DELETE FROM students WHERE id = :i"), {"i": other.students[0]}).rowcount == 0
    with pytest.raises(DBAPIError), tenant_session(school.id) as db:
        db.execute(text("INSERT INTO rooms (id, tenant_id, name, kind, capacity) VALUES (:i, :t, 'Stolen', 'classroom', 1)"), {"i": uuid.uuid4(), "t": other.id})


def test_database_refuses_a_reference_to_another_school(school, other):
    """Even a bug in the application can't enrol a student in another school's section."""
    with pytest.raises(IntegrityError), tenant_session(school.id) as db:
        db.add(Enrolment(academic_year_id=school.year, student_id=school.students[0], class_id=school.classes[school.top], section_id=other.section, started_on=TODAY))
        db.flush()
    with tenant_session(school.id) as db:
        assert db.get(Section, other.section) is None


def test_financial_and_audit_history_is_append_only(school):
    for statement in ("DELETE FROM audit_logs", "UPDATE audit_logs SET actor = 'x'", "DELETE FROM fee_ledger", "UPDATE fee_ledger SET credit_paise = 1", "DELETE FROM receipts",
                      "UPDATE receipts SET number = 'x'", "DELETE FROM payments", "SELECT password_hash FROM users", "SELECT * FROM auth_sessions", "UPDATE subscriptions SET status = 'active'", "UPDATE tenants SET status = 'active'"):
        with pytest.raises(DBAPIError, match="permission denied"), tenant_session(school.id) as db:
            db.execute(text(statement))


def test_every_register_hides_other_schools(school, other):
    """Walks every register in the application, not a chosen few."""
    fill_registers(other)
    assert other.unfilled == {}
    admin, checked = school.as_("school_admin"), set()
    counsellor = school.as_("counsellor")
    with tenant_session(other.id) as db:
        foreign = {key: list(db.scalars(select(r.model.id).limit(3))) for key, r in RESOURCES.items()}
    for key, resource in RESOURCES.items():
        api = counsellor if resource.read.startswith("counselling") else admin
        own = {row["id"] for row in api.get(resource.path, page_size=200)["items"]}
        for record in foreign[key]:
            assert str(record) not in own, key
            api.get(f"{resource.path}/{record}", 404)
            if resource.write and "update" in resource.actions:
                assert api.patch(f"{resource.path}/{record}", {}, None).status_code == 404, key
            if resource.write and "delete" in resource.actions:
                assert api.call("DELETE", f"{resource.path}/{record}", None).status_code == 404, key
            checked.add(key)
    assert set(RESOURCES) - checked == {"salary_history", "stock_movements"}  # written only by their own workflows


@pytest.mark.parametrize("path", [
    "/students/{student}", "/fees/students/{student}", "/library/loans?student_id={student}", "/academics/sections/{section}/roster", "/attendance/sheet?section_id={section}", "/attendance/register?section_id={section}&month=2026-12-01",
    "/employees/{employee}/profile", "/report-cards?section_id={section}", "/privacy/students/{student}/export", "/attachments/students/{student}", "/canteen/students/{student}", "/promotions/{section}", "/analytics/students/{student}", "/co-scholastic/{section}",
])
def test_workflow_routes_hide_other_schools(school, other, path):
    response = school.as_("school_admin").get(path.format(student=other.students[0], section=other.section, employee=other.employees["teacher"]), None)
    assert response.status_code in (403, 404) or response.json() == []


def test_writes_cannot_name_another_schools_records(school, other):
    admin = school.as_("school_admin")
    admin.post("/academics/teaching", {"academic_year_id": str(school.year), "section_id": str(other.section), "subject_id": str(school.subjects["MAT"]), "employee_id": str(school.employees["teacher"])}, 422)
    admin.put(f"/students/{school.students[2]}/section", {"section_id": str(other.section)}, 422)
    admin.post("/attendance/sheet", {"section_id": str(other.section), "date": TODAY.isoformat()}, 404)
    admin.post("/fees/collect", {"student_id": str(other.students[0]), "amount_paise": 100, "mode": "cash", "idempotency_key": "cross-school-1"}, 404)
    admin.post("/transport/allocations", {"student_id": str(other.students[0]), "route_id": str(uuid.uuid4()), "stop_id": str(uuid.uuid4())}, 422)
    admin.put(f"/users/{other.users['teacher']['membership']}/access", {"active": False}, 404)
    admin.put(f"/users/{other.users['teacher']['membership']}/roles", {"role_ids": [str(school.roles["teacher"])]}, 404)
    admin.put(f"/users/{school.users['teacher2']['membership']}/roles", {"role_ids": [str(other.roles["school_admin"])]}, 422)


def test_a_school_id_in_the_request_is_ignored_or_refused(school, other):
    admin = school.as_("school_admin")
    admin.post("/academics/rooms", {"name": "Lab 9", "tenant_id": str(other.id)}, 422)
    rooms = admin.get("/academics/rooms", tenant_id=str(other.id))["items"]
    assert all(r["labels"] is not None for r in rooms)
    with tenant_session(other.id) as db:
        assert db.scalar(text("SELECT count(*) FROM rooms WHERE name = 'Lab 9'")) == 0


def test_search_stays_inside_the_school(school, other):
    with tenant_session(other.id) as db:
        db.get_one(Student, other.students[0]).full_name = "Zyphora Uniquename"
    assert school.as_("school_admin").get("/search", q="Zyphora") == []
    assert other.as_("school_admin").get("/search", q="Zyphora")[0]["title"] == "Zyphora Uniquename"


def test_one_person_in_two_schools_sees_one_at_a_time(school, other, client):
    from app.core.db import platform_session
    from app.modules.identity import service as identity

    with platform_session() as db:
        second = identity.add_membership(db, other.id, school.users["accountant"]["user"], [other.roles["teacher"]])
        second_id = second.id
    api = school.as_("accountant")
    assert api.get("/auth/me")["school"]["id"] == str(school.id)
    api.post(f"/auth/switch/{second_id}", status=204)
    me = api.get("/auth/me")
    assert me["school"]["id"] == str(other.id) and "fees.collect" not in me["permissions"]
    api.get("/fees/summary", 403)
    api.post(f"/auth/switch/{school.users['accountant']['membership']}", status=204)
    assert "fees.collect" in api.get("/auth/me")["permissions"]
    api.post(f"/auth/switch/{other.users['teacher']['membership']}", status=404)
