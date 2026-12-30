"""Sign-in, sessions, roles and what each kind of person may reach."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app import jobs
from app.core.db import platform_session
from app.modules.identity.models import AuthSession, AuthToken, User
from tests.world import PASSWORD, TODAY, platform_user

WEB = {"X-Satrika-Client": "web"}


def mails(to: str) -> list[tuple[str, str]]:
    """Emails queued for an address, newest last."""
    found = []
    for queue in jobs.broker.queues.values():
        for raw in list(queue.queue):
            from dramatiq import Message

            message = Message.decode(raw)
            if message.actor_name == "send_email" and message.args[0] == to:
                found.append((message.args[1], message.args[2]))
    return found


def token_in(body: str) -> str:
    return re.search(r"token=([\w-]+)", body).group(1)


def login(client, identifier, password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})


def test_login_works_with_email_or_username(client, school):
    for who in ("teacher", "student"):
        person = school.users[who]
        response = login(client, person["email"] or person["username"])
        assert response.status_code == 200
        assert "httponly" in response.headers["set-cookie"].lower() and "samesite=strict" in response.headers["set-cookie"].lower()
        assert "refresh" not in response.text


def test_wrong_details_all_look_the_same(client, school):
    answers = {login(client, school.users["teacher"]["email"], "wrong-password").text, login(client, "nobody@nowhere.example", "wrong-password").text}
    bodies = {re.sub(r'"request_id":"\w+"', "", a) for a in answers}
    assert len(bodies) == 1 and "don't match" in bodies.pop()


def test_login_is_rate_limited(client, school):
    codes = [login(client, school.users["librarian"]["email"], "wrong-password").status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[-1] == 429


def test_refresh_rotates_and_detects_a_copied_token(client, school):
    client.cookies.clear()
    login(client, school.users["principal"]["email"])
    first = client.cookies.get("satrika_session")
    assert client.post("/api/v1/auth/refresh", headers=WEB).status_code == 200
    second = client.cookies.get("satrika_session")
    assert first != second
    session_id = uuid.UUID(first.split(".")[0])
    with platform_session() as db:
        db.get_one(AuthSession, session_id).rotated_at = datetime.now(UTC) - timedelta(minutes=5)
    client.cookies.clear()
    stolen = client.post("/api/v1/auth/refresh", headers=WEB | {"Cookie": f"satrika_session={first}"})
    assert stolen.status_code == 401
    # The real session is closed too, because either side could be the thief.
    assert client.post("/api/v1/auth/refresh", headers=WEB | {"Cookie": f"satrika_session={second}"}).status_code == 401
    with platform_session() as db:
        assert db.get_one(AuthSession, session_id).revoke_reason == "token_reuse"


def test_refresh_needs_the_app_header(client, school):
    client.cookies.clear()
    login(client, school.users["principal"]["email"])
    assert client.post("/api/v1/auth/refresh").status_code == 403


def test_logout_ends_the_session_at_once(client, school):
    client.cookies.clear()
    token = login(client, school.users["receptionist"]["email"]).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=WEB).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_password_reset(client, school):
    person = school.users["hostel_warden"]
    client.cookies.clear()
    old = login(client, person["email"]).json()["access_token"]
    assert client.post("/api/v1/auth/forgot-password", json={"email": person["email"]}).status_code == 202
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@nowhere.example"})
    assert unknown.status_code == 202
    token = token_in(mails(person["email"])[-1][1])
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "Copper-Kettle-88"}).status_code == 204
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "Copper-Kettle-99"}).status_code == 410
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    assert login(client, person["email"]).status_code == 401
    assert login(client, person["email"], "Copper-Kettle-88").status_code == 200
    with platform_session() as db:
        assert token not in {t.token_hash for t in db.scalars(select(AuthToken))}


def test_invitation(client, school):
    admin, email = school.as_("school_admin"), f"new{uuid.uuid4().hex[:6]}@school.example"
    admin.post("/users/invite", {"name": "New Teacher", "email": email, "role_ids": [str(school.roles["teacher"])]}, 201)
    assert login(client, email, "anything-at-all").status_code == 401
    token = token_in(mails(email)[-1][1])
    assert client.get("/api/v1/auth/invite", params={"token": token}).json()["email"] == email
    accepted = client.post("/api/v1/auth/accept-invite", json={"token": token, "password": "Copper-Kettle-88"})
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {accepted.json()['access_token']}"}).json()
    assert me["portal"] == "teacher" and me["school"]["id"] == str(school.id)


def test_one_time_password_must_be_changed(client, school):
    made = school.as_("school_admin").post("/users/login", {"person": "student", "person_id": str(school.students[2])}, 201)
    client.cookies.clear()
    token = login(client, made["username"], made["password"]).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/family/children", headers=headers).json()["error"]["code"] == "password_change_required"
    assert client.post("/api/v1/auth/change-password", headers=headers, json={"current": made["password"], "password": "Copper-Kettle-88"}).status_code == 204
    assert client.get("/api/v1/family/children", headers=headers).status_code == 200


@pytest.mark.parametrize("password", ["short", "password12", "aaaaaaaaaaaa", "teacher12345"])
def test_weak_passwords_are_refused(client, school, password):
    api = school.as_("teacher")
    assert api.post("/auth/change-password", {"current": PASSWORD, "password": password}, None).status_code == 422


# Roles -------------------------------------------------------------------------------------------------------

FORBIDDEN = {
    "teacher": ["GET /fees/summary", "GET /employees", "GET /payroll", "GET /audit", "GET /counselling", "GET /expenses", "POST /exams", "GET /users", "GET /complaints", "PATCH /school", "GET /subscription", "POST /students"],
    "accountant": ["POST /attendance/sheet", "GET /employees", "GET /payroll", "GET /counselling", "GET /incidents", "GET /exams", "GET /audit", "GET /courses", "POST /roles"],
    "hr_manager": ["GET /fees/summary", "GET /students", "GET /exams", "GET /counselling", "GET /applications", "GET /audit"],
    "exam_coordinator": ["GET /fees/summary", "GET /payroll", "GET /employees", "GET /counselling", "GET /applications"],
    "librarian": ["GET /fees/summary", "GET /employees", "GET /exams", "GET /payroll", "GET /attendance/day", "GET /incidents"],
    "transport_manager": ["GET /fees/summary", "GET /employees", "GET /exams", "GET /library/books", "GET /attendance/day"],
    "receptionist": ["GET /fees/summary", "GET /payroll", "GET /exams", "GET /counselling", "GET /incidents"],
    "hostel_warden": ["GET /fees/summary", "GET /payroll", "GET /exams", "GET /counselling"],
    "counsellor": ["GET /fees/summary", "GET /payroll", "GET /exams", "GET /employees", "GET /audit"],
    "inventory_manager": ["GET /fees/summary", "GET /students", "GET /payroll", "GET /exams"],
    "school_admin": ["GET /counselling", "GET /platform/schools", "GET /platform/dashboard"],
    "principal": ["GET /counselling", "PATCH /school", "POST /roles", "POST /fees/collect", "GET /platform/schools"],
    "student": ["GET /students", "GET /fees/summary", "GET /employees", "GET /exams", "GET /courses", "GET /mark-sheets", "GET /audit", "GET /users", "GET /lookups/students", "GET /question-banks", "GET /announcements"],
    "parent": ["GET /students", "GET /fees/summary", "GET /employees", "GET /exams", "GET /courses", "GET /audit", "GET /lookups/students", "GET /complaints", "GET /incidents", "GET /learn/courses"],
}


@pytest.mark.parametrize("role", FORBIDDEN)
def test_roles_are_kept_out_of_other_departments(school, role):
    api = school.as_(role)
    for entry in FORBIDDEN[role]:
        method, path = entry.split()
        response = api.call(method, path, None, json={} if method != "GET" else None)
        assert response.status_code == 403, f"{role} reached {entry}: {response.status_code}"


def test_signed_out_requests_are_refused(client):
    from app.main import app

    open_paths, wrong = re.compile(r"^/api/v1/(auth/(login|refresh|logout|register|verify-email|resend-verification|forgot-password|reset-password|invite|accept-invite)|public/|payments/webhook/|files/\{school\})"), []
    client.cookies.clear()
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith("/api/") or open_paths.match(path):
            continue
        for method in operations:
            response = client.request(method.upper(), re.sub(r"\{\w+\}", str(uuid.uuid4()), path), json={} if method != "get" else None)
            if response.status_code != 401:
                wrong.append(f"{method} {path} {response.status_code}")
    assert wrong == []


def test_teacher_sees_only_assigned_students(school):
    teacher = school.as_("teacher")
    names = {s["id"] for s in teacher.get("/students", page_size=200)["items"]}
    assert names == {str(s) for s in school.students}
    teacher.get(f"/students/{school.students_b[0]}", 404)
    teacher.get("/attendance/sheet", 403, section_id=str(school.section_b))
    teacher.post("/attendance/sheet", {"section_id": str(school.section_b), "date": TODAY.isoformat()}, 403)
    assert {o["id"] for o in teacher.get("/lookups/students")} == {str(s) for s in school.students}


FAMILY = ["home", "profile", "attendance", "timetable", "exams", "results", "assignments", "learning", "fees", "transport", "library", "calendar", "conduct", "events"]


def test_parents_and_students_reach_only_their_own_child(school):
    for who, own, stranger in (("parent", school.students[0], school.students[1]), ("student", school.students[0], school.students_b[0])):
        api = school.as_(who)
        for page in FAMILY:
            api.get(f"/family/{own}/{page}")
            api.get(f"/family/{stranger}/{page}", 404)
        assert [c["id"] for c in api.get("/family/children")] == [str(own)]
    parent = school.as_("parent")
    for path, body in (("leave", {"from_date": TODAY.isoformat(), "to_date": TODAY.isoformat(), "reason": "Fever"}), ("complaints", {"category": "other", "subject": "Hello there", "body": "Something"}), ("pay", {"invoice_ids": [str(uuid.uuid4())]}),
                       ("privacy/consent", {"purpose": "photographs", "given": True}), ("privacy/requests", {"kind": "access", "details": "Please send it"})):
        parent.post(f"/family/{school.students[1]}/{path}", body, 404)


def test_students_cannot_act_as_parents(school):
    student, own = school.as_("student"), school.students[0]
    student.post(f"/family/{own}/leave", {"from_date": TODAY.isoformat(), "to_date": TODAY.isoformat(), "reason": "Fever"}, 403)
    student.post(f"/family/{own}/pay", {"invoice_ids": [str(uuid.uuid4())]}, 403)
    student.get(f"/family/{own}/privacy", 403)
    student.get(f"/family/{own}/meetings", 403)


def test_unlinking_a_guardian_removes_access_immediately(school):
    parent, admin, child = school.as_("parent2"), school.as_("school_admin"), school.students[1]
    parent.get(f"/family/{child}/home")
    admin.post(f"/students/{child}/guardians", {"full_name": "New Guardian", "phone": "+91 50000 77777", "relation": "father"}, 201)
    links = admin.get(f"/students/{child}")["guardians"]
    old = next(g for g in links if g["user_id"])
    admin.delete(f"/students/{child}/guardians/{old['link_id']}")
    parent.get(f"/family/{child}/home", 404)
    assert parent.get("/family/children") == []


def test_custom_roles_and_live_permission_changes(school):
    admin, librarian = school.as_("school_admin"), school.as_("librarian")
    role = admin.post("/roles", {"name": "Sports desk", "permissions": ["events.read", "events.write"], "portal": "staff"}, 201)
    librarian.get("/incidents", 403)
    admin.put(f"/users/{school.users['librarian']['membership']}/roles", {"role_ids": [role["id"], str(school.roles["librarian"])]}, 204)
    librarian.post("/events", {"title": "Sports day", "starts_at": "2027-01-10T09:00:00Z", "ends_at": "2027-01-10T12:00:00Z"}, 201)
    admin.delete(f"/roles/{role['id']}", 409)
    admin.put(f"/users/{school.users['librarian']['membership']}/roles", {"role_ids": [str(school.roles["librarian"])]}, 204)
    librarian.post("/events", {"title": "Again", "starts_at": "2027-01-10T09:00:00Z", "ends_at": "2027-01-10T12:00:00Z"}, 403)
    admin.post("/roles", {"name": "Bad", "permissions": ["everything.all"]}, 422)


def test_administrators_cannot_lock_themselves_out(school):
    admin = school.as_("school_admin")
    own = school.users["school_admin"]["membership"]
    admin.put(f"/users/{own}/access", {"active": False}, 409)
    admin.put(f"/users/{own}/roles", {"role_ids": [str(school.roles["teacher"])]}, 409)
    admin.put(f"/roles/{school.roles['school_admin']}", {"name": "Admin", "permissions": ["school.read"], "portal": "admin"}, 409)


def test_suspended_access_and_suspended_school(client, school):
    from tests.world import School

    target = School(client, "Suspended School", students=2)
    admin, teacher = target.as_("school_admin"), target.as_("teacher")
    admin.put(f"/users/{target.users['teacher']['membership']}/access", {"active": False}, 204)
    teacher.get("/students", 403)
    owner = platform_user(client)
    owner.post(f"/platform/schools/{target.id}/status", {"status": "suspended", "reason": "Unpaid invoices"})
    assert admin.get("/students", 403)["error"]["code"] == "school_suspended"
    owner.post(f"/platform/schools/{target.id}/status", {"status": "active", "reason": "Paid now"})
    admin.get("/students")


def test_platform_roles(client, school):
    support, finance, owner = (platform_user(client, r) for r in ("support", "finance", "owner"))
    support.get("/platform/schools")
    support.get("/platform/invoices", 403)
    support.get("/platform/audit", 403)
    finance.get("/platform/invoices")
    finance.post(f"/platform/schools/{school.id}/status", {"status": "suspended", "reason": "Not allowed"}, 403)
    owner.get("/platform/audit")
    # Platform staff have no way into a school's own records.
    owner.get("/students", 403)
    owner.get("/fees/summary", 403)


def test_sensitive_student_details_need_their_own_permission(school):
    admin, child = school.as_("school_admin"), school.students[3]
    admin.patch(f"/students/{child}", {"medical_notes": "Asthma. Carries an inhaler.", "social_category": "general"})
    assert admin.get(f"/students/{child}")["student"]["medical_notes"].startswith("Asthma")
    for who in ("teacher", "accountant", "librarian"):
        body = school.as_(who).get(f"/students/{child}")
        assert "medical_notes" not in body["student"] and "social_category" not in body["student"] and "Asthma" not in str(body)
    log = admin.get("/audit", entity="students", entity_id=str(child))
    assert "Asthma" not in str(log)


def test_files_are_checked_and_private(client, school, other):
    admin, png = school.as_("school_admin"), b"\x89PNG\r\n\x1a\n" + b"0" * 64
    upload = lambda name, content, kind="student", api=admin, status=201: api.post("/files", status=status, files={"file": (name, content)}, data={"kind": kind})  # noqa: E731
    upload("page.html", b"<script>alert(1)</script>", status=422)
    upload("photo.svg", b"<svg onload='x'/>", status=422)
    upload("photo.png", b"MZ fake program", status=422)
    upload("empty.pdf", b"", status=422)
    upload("x.png", png, api=school.as_("student"), status=403)
    file = upload("birth certificate.png", png)
    admin.post("/attachments", {"entity": "students", "entity_id": str(school.students[0]), "file_id": file["id"], "label": "Birth certificate"}, 201)
    link = admin.get(f"/files/{file['id']}/link")["url"]
    opened = client.get(link)
    assert opened.content == png and opened.headers["x-content-type-options"] == "nosniff" and "sandbox" in opened.headers["content-security-policy"]
    assert client.get(link, headers={"Range": "bytes=0-3"}).content == png[:4]
    assert client.get(link[:-4] + "0000").status_code == 410
    school.as_("parent").get(f"/files/{file['id']}/link")
    for stranger in (school.as_("parent_b"), school.as_("student_b"), school.as_("librarian"), school.as_("accountant"), other.as_("school_admin")):
        stranger.get(f"/files/{file['id']}/link", 404)


def test_error_messages_do_not_leak(client, school):
    response = school.as_("school_admin").get("/students", None, q="'; DROP TABLE students; --")
    assert response.status_code == 200 and response.json()["total"] == 0
    bad = school.as_("school_admin").get("/students/not-a-uuid", None)
    assert bad.status_code == 422 and "Traceback" not in bad.text
    with platform_session() as db:
        assert db.scalar(text("SELECT count(*) FROM students")) > 0
        assert db.scalar(select(User.id).limit(1))


def test_security_headers(client):
    headers = client.get("/health/live").headers
    assert headers["x-frame-options"] == "SAMEORIGIN" and headers["x-content-type-options"] == "nosniff"
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and set(ready.json().values()) == {"ok"}
