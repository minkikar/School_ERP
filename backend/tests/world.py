"""Builds a small, complete school directly through the services, and signs people in."""

import uuid
from datetime import UTC, date, datetime, timedelta
from itertools import count
from typing import Any

from sqlalchemy import select

from app.core.context import Ctx
from app.core.db import platform_session, tenant_session
from app.core.security import digest, hash_password, issue_access_token
from app.modules.academics import models as a
from app.modules.academics.service import apply_board
from app.modules.identity import service as identity
from app.modules.identity.models import AuthSession, User
from app.modules.onboarding.router import add_defaults, create_classes
from app.modules.people import service as people
from app.modules.people.models import Employee, Guardian, Student, StudentGuardian
from app.modules.platform.models import Plan, SaasInvoice, Subscription

PASSWORD = "Peacock-Lantern-47"
HASH = hash_password(PASSWORD)
STAFF = ("school_admin", "principal", "teacher", "accountant", "hr_manager", "exam_coordinator", "librarian", "transport_manager", "receptionist", "hostel_warden", "counsellor", "inventory_manager")
_serial = count(1)
TODAY = date.today()


class Api:
    """A signed-in client that checks the status code of every call."""

    def __init__(self, client: Any, token: str) -> None:
        self.client, self.headers = client, {"Authorization": f"Bearer {token}"}

    def call(self, method: str, path: str, status: int | None = 200, **kwargs: Any) -> Any:
        response = self.client.request(method, f"/api/v1{path}", headers=self.headers, **kwargs)
        if status is not None:
            assert response.status_code == status, f"{method} {path} gave {response.status_code}: {response.text[:600]}"
        if status is None:
            return response
        return response.json() if response.content and "json" in response.headers.get("content-type", "") else response

    def get(self, path: str, status: int | None = 200, **params: Any) -> Any:
        return self.call("GET", path, status, params=params or None)

    def post(self, path: str, body: Any = None, status: int | None = 200, **kwargs: Any) -> Any:
        return self.call("POST", path, status, json=body, **kwargs) if "files" not in kwargs else self.call("POST", path, status, **kwargs)

    def put(self, path: str, body: Any = None, status: int | None = 200) -> Any:
        return self.call("PUT", path, status, json=body)

    def patch(self, path: str, body: Any = None, status: int | None = 200) -> Any:
        return self.call("PATCH", path, status, json=body)

    def delete(self, path: str, status: int | None = 204) -> Any:
        return self.call("DELETE", path, status)


def working_day(day: date) -> date:
    """The latest Monday-to-Saturday date on or before ``day``."""
    return day - timedelta(days=1) if day.weekday() == 6 else day


class School:
    def __init__(self, client: Any, name: str, *, students: int = 4, levels: tuple[int, int] = (9, 10), plan: str = "enterprise") -> None:
        self.client, self.name, self.users, self._tokens = client, name, {}, {}
        key = next(_serial)
        with platform_session() as db:
            tenant, roles = identity.create_school(db, name=f"{name} {key}", email=f"office{key}@school.example", phone=None, city="Pune", state="Maharashtra", board_code="cbse", status="active")
            tenant.address, tenant.principal_name = "12 Example Road", "Dr Example"
            self.id, self.slug = tenant.id, tenant.slug
            plan_row = db.scalars(select(Plan).where(Plan.code == plan)).one()
            db.add(Subscription(tenant_id=tenant.id, plan_id=plan_row.id, status="active", price_paise=plan_row.monthly_paise, period_start=TODAY, period_end=TODAY + timedelta(days=29)))
            self.roles = {code: r.id for code, r in roles.items()}
            for code in STAFF:
                self._person(db, code, f"{code.replace('_', ' ').title()} {key}", f"{code}{key}@school.example", code)
            self._person(db, "teacher2", f"Second Teacher {key}", f"teacher2{key}@school.example", "teacher")
        with tenant_session(self.id) as db:
            start = date(TODAY.year if TODAY.month >= 4 else TODAY.year - 1, 4, 1)
            year = a.AcademicYear(name=f"{start.year}-{str(start.year + 1)[2:]}", starts_on=start, ends_on=date(start.year + 1, 3, 31), is_current=True)
            db.add(year)
            db.flush()
            self.year = year.id
            create_classes(db, *levels, ["A", "B"], 40, True)
            apply_board(db, "cbse")
            add_defaults(db)
            self.employees: dict[str, uuid.UUID] = {}
            for code in (*STAFF, "teacher2"):
                employee = Employee(employee_no=f"E{len(self.employees) + 1:03d}", full_name=self.users[code]["name"], gender="female", phone="+91 50000 00001", joined_on=start - timedelta(days=700), is_teaching=code in ("teacher", "teacher2", "principal"), user_id=self.users[code]["user"])
                db.add(employee)
                self.employees[code] = employee.id
            db.flush()
            self.classes = {c.level: c.id for c in db.scalars(select(a.SchoolClass))}
            self.sections = {(level, s.name): s.id for level, c in self.classes.items() for s in db.scalars(select(a.Section).where(a.Section.class_id == c))}
            self.subjects = {s.code: s.id for s in db.scalars(select(a.Subject))}
            top, first = levels[1], self.sections[levels[1], "A"]
            self.top, self.section, self.section_b = top, first, self.sections[top, "B"]
            section = db.get_one(a.Section, first)
            section.class_teacher_id = self.employees["teacher"]
            links = [s for s, in db.execute(select(a.ClassSubject.subject_id).where(a.ClassSubject.class_id == self.classes[top]))]
            db.add_all(a.TeachingAssignment(academic_year_id=year.id, section_id=first, subject_id=s, employee_id=self.employees["teacher"]) for s in links)
            db.add_all(a.TeachingAssignment(academic_year_id=year.id, section_id=self.section_b, subject_id=s, employee_id=self.employees["teacher2"]) for s in links)
            db.flush()
            self.students: list[uuid.UUID] = []
            self.students_b: list[uuid.UUID] = []
            for target, bucket in ((first, self.students), (self.section_b, self.students_b)):
                for n in range(students):
                    student = people.admit(db, None, {"full_name": f"{'Asha Bela Chetan Divya Esha Farid'.split()[n % 6]} {'A' if target == first else 'B'}{n + 1}", "gender": "female" if n % 2 == 0 else "male", "date_of_birth": date(start.year - 15, 6, 10),
                                                      "admitted_on": start, "section_id": target, "guardians": [{"full_name": f"Parent {key} {'A' if target == first else 'B'}{n + 1}", "phone": f"+91 5{key:04d} {len(self.students) * 100 + len(self.students_b) * 7 + n:05d}", "relation": "mother"}]})
                    bucket.append(student.id)
        if students < 2:
            return
        with platform_session() as db:
            self._family(db, "parent", self.students[0], key)
            self._family(db, "parent2", self.students[1], key)
            self._family(db, "parent_b", self.students_b[0], key)
            self._student(db, "student", self.students[0], key)
            self._student(db, "student2", self.students[1], key)
            self._student(db, "student_b", self.students_b[0], key)

    def _person(self, db: Any, label: str, name: str, email: str | None, role: str, username: str | None = None) -> uuid.UUID:
        user = User(full_name=name, email=email, username=username, password_hash=HASH, email_verified_at=datetime.now(UTC))
        db.add(user)
        db.flush()
        membership = identity.add_membership(db, self.id, user.id, [self.roles[role]])
        self.users[label] = {"user": user.id, "membership": membership.id, "email": email, "username": username, "name": name}
        return user.id

    def _family(self, db: Any, label: str, student_id: uuid.UUID, key: int) -> None:
        guardian = db.scalars(select(Guardian).join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id).where(StudentGuardian.student_id == student_id)).first()
        guardian.user_id = self._person(db, label, guardian.full_name, f"{label}{key}@family.example", "parent")

    def _student(self, db: Any, label: str, student_id: uuid.UUID, key: int) -> None:
        student = db.get(Student, student_id)
        student.user_id = self._person(db, label, student.full_name, None, "student", f"{label}{key}@{self.slug}")

    def as_(self, label: str) -> Api:
        """Signed in as someone, without going through the login form. Login itself has its own tests."""
        if label not in self._tokens:
            person = self.users[label]
            with platform_session() as db:
                session = AuthSession(user_id=person["user"], membership_id=person["membership"], refresh_hash=digest(uuid.uuid4().hex), expires_at=datetime.now(UTC) + timedelta(days=1))
                db.add(session)
                db.flush()
                self._tokens[label] = issue_access_token(person["user"], session.id)[0]
        return Api(self.client, self._tokens[label])

    def ctx(self, label: str = "school_admin") -> Ctx:
        from app.core.context import build_context
        from app.core.security import read_access_token

        self.as_(label)
        claims = read_access_token(self._tokens[label])
        return build_context(uuid.UUID(claims["sid"]), uuid.UUID(claims["sub"]))

    def db(self) -> Any:
        return tenant_session(self.id)

    def paid_history(self, amount: int = 100) -> None:
        with platform_session() as db:
            db.add(SaasInvoice(tenant_id=self.id, number=f"T-{uuid.uuid4().hex[:8]}", description="Test", amount_paise=amount, status="paid", issued_on=TODAY, due_on=TODAY, period_start=TODAY, period_end=TODAY))


def platform_user(client: Any, role: str = "owner") -> Api:
    with platform_session() as db:
        user = User(full_name=f"Platform {role}", email=f"{role}-{uuid.uuid4().hex[:8]}@satrika.example", password_hash=HASH, email_verified_at=datetime.now(UTC), platform_role=role)
        db.add(user)
        db.flush()
        session = AuthSession(user_id=user.id, refresh_hash=digest(uuid.uuid4().hex), expires_at=datetime.now(UTC) + timedelta(days=1))
        db.add(session)
        db.flush()
        return Api(client, issue_access_token(user.id, session.id)[0])


# One record in every register ---------------------------------------------------------------------------------

SPECIAL = {
    "gate_passes": {"reason": "Doctor's visit. Authorised by the mother"}, "campuses": {"code": "ANNEX"}, "salary_components": {"is_basic": False}, "concession_types": {"percent": 10},
    "hostel_leaves": {"leaves_at": "2027-01-05T10:00:00Z", "returns_at": "2027-01-07T10:00:00Z"}, "academic_years": {"starts_on": "2031-04-01", "ends_on": "2032-03-31"}, "classes": {"level": 1}, "periods": {"position": 40, "starts_at": "19:00", "ends_at": "19:40"},
    "school_events": {"starts_at": "2027-02-01T09:00:00Z", "ends_at": "2027-02-01T12:00:00Z"},
}


def sample(field: dict[str, Any], references: dict[str, str], key: str) -> Any:
    kind = field["kind"]
    if kind == "reference":
        return references.get(field["reference"])
    if kind == "choice":
        return field["choices"][0]
    fixed = {"email": "sample@school.example", "phone": "+91 50000 12345", "integer": 1, "decimal": 1, "money": 1000, "boolean": False, "date": TODAY.isoformat(), "datetime": datetime.now(UTC).isoformat(), "time": "10:00", "weekday": 0, "json": []}
    return fixed.get(kind, f"Sample {key}"[: field.get("max_length", 60)])


def fill_registers(school: School) -> dict[str, dict[str, Any]]:
    """Creates a record in every register through the API, in whatever order their references allow."""
    from app.modules.hostel.models import Hostel, HostelAllocation, HostelBed, HostelRoom

    made: dict[str, dict[str, Any]] = {}
    with school.db() as db:
        hostel = Hostel(name="Sample hostel", kind="mixed", monthly_fee_paise=500_000)
        db.add(hostel)
        db.flush()
        room = HostelRoom(hostel_id=hostel.id, name="R1")
        db.add(room)
        db.flush()
        bed = HostelBed(room_id=room.id, name="Bed 1")
        db.add(bed)
        db.flush()
        db.add(HostelAllocation(student_id=school.students[0], bed_id=bed.id, started_on=TODAY))
    references = {"students": str(school.students[0]), "employees": str(school.employees["teacher2"]), "sections": str(school.section), "classes": str(school.classes[school.top]), "academic_years": str(school.year), "hostels": str(hostel.id)}
    pending = {}
    for label in ("school_admin", "counsellor"):
        for meta in school.as_(label).get("/meta/resources"):
            if "create" in meta["actions"]:
                pending.setdefault(meta["key"], (label, meta))
    problems: dict[str, str] = {}
    for _ in range(4):
        for key, (label, meta) in list(pending.items()):
            fields = [f for f in meta["fields"] if f["editable"] and (f["required"] or f["kind"] == "reference")]
            if missing := [f["reference"] for f in fields if f["required"] and f["kind"] == "reference" and f["reference"] not in references]:
                problems[key] = f"needs {missing}"
                continue
            body = {f["name"]: value for f in fields if (value := sample(f, references, key)) is not None and (f["required"] or f["reference"] != meta["path"].rsplit("/", 1)[-1])} | SPECIAL.get(key, {})
            body = {k: v for k, v in body.items() if not (k in ("next_class_id", "head_id") or (key == "drivers" and k == "employee_id"))}
            response = school.as_(label).call("POST", meta["path"].removeprefix("/api/v1"), None, json=body)
            if response.status_code == 201:
                made[key] = {"id": response.json()["id"], "label": label, "path": meta["path"].removeprefix("/api/v1"), "meta": meta}
                from app.core.crud import RESOURCES

                references.setdefault(RESOURCES[key].model.__tablename__, response.json()["id"])
                pending.pop(key)
                problems.pop(key, None)
            else:
                problems[key] = response.text[:200]
    school.unfilled = problems
    return made
