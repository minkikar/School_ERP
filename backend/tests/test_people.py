"""Admissions, student records, imports, promotion and leaving."""

import io
from datetime import date

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from app.modules.academics.models import AcademicYear
from app.modules.people.models import Enrolment
from tests.world import TODAY, School


def child(year, **extra):
    return {"child_name": "Meera Test", "gender": "female", "date_of_birth": f"{TODAY.year - 15}-06-01", "guardian_name": "Test Mother", "phone": "+91 50000 11111", "email": "mother@family.example"} | extra


def test_admission_from_enquiry_to_student(school):
    desk, principal, accountant = school.as_("receptionist"), school.as_("principal"), school.as_("accountant")
    enquiry = desk.post("/enquiries", {"child_name": "Meera Test", "guardian_name": "Test Mother", "phone": "+91 50000 11111", "source": "referral", "class_id": str(school.classes[10])}, 201)
    made = desk.post("/applications", child(school.year, class_id=str(school.classes[10]), enquiry_id=enquiry["id"], fee_paise=50_000), 201)
    assert desk.get(f"/enquiries/{enquiry['id']}")["stage"] == "applied"
    desk.post("/applications", child(school.year, class_id=str(school.classes[10])), 409)
    path = f"/applications/{made['id']}"
    desk.post(f"{path}/move", {"status": "enrolled"}, 422)
    desk.post(f"{path}/move", {"status": "approved"}, 409)
    desk.post(f"{path}/move", {"status": "documents_pending"}, 422)
    desk.post(f"{path}/move", {"status": "under_review"})
    desk.post(f"{path}/move", {"status": "approved"}, 403)
    principal.post(f"{path}/move", {"status": "approved", "note": "Welcome"})
    enrol = {"section_id": str(school.section)}
    principal.post(f"{path}/enrol", enrol, 409)
    accountant.post(f"{path}/fee", {"reference": "R-1"})
    principal.post(f"{path}/enrol", {"section_id": str(school.sections[9, "A"])}, 422)
    desk.post(f"{path}/enrol", enrol, 403)
    student = principal.post(f"{path}/enrol", enrol, 201)
    principal.post(f"{path}/enrol", enrol, 409)
    profile = principal.get(f"/students/{student['student_id']}")
    assert profile["guardians"][0]["full_name"] == "Test Mother" and profile["enrolments"][0]["section"] == "Class 10 A"
    assert [e["to_status"] for e in desk.get(path)["events"]][-1] == "enrolled"
    assert principal.get("/applications/summary")["applications"]["enrolled"] == 1


def test_online_application_and_tracking(client, school):
    form = client.get(f"/api/v1/public/admissions/{school.slug}").json()
    body = child(school.year, class_id=form["classes"][0]["id"], child_name="Web Child", phone="+91 50000 22222")
    made = client.post(f"/api/v1/public/admissions/{school.slug}", json=body).json()
    track = lambda code: client.get(f"/api/v1/public/admissions/{school.slug}/track", params={"number": made["number"], "code": code})  # noqa: E731
    assert track(made["tracking_code"]).json()["status"] == "submitted"
    assert track("wrong-code").status_code == 404
    assert client.get("/api/v1/public/admissions/no-such-school").status_code == 404
    assert client.post(f"/api/v1/public/admissions/{school.slug}", json=body | {"status": "approved"}).status_code == 422


def test_brothers_and_sisters_share_a_guardian(school):
    admin = school.as_("school_admin")
    guardian = {"full_name": "Shared Parent", "phone": "+91 50000 33333", "relation": "father"}
    ids = [admin.post("/students", {"full_name": n, "gender": "male", "date_of_birth": f"{TODAY.year - 14}-01-01", "section_id": str(school.sections[9, "A"]), "guardians": [guardian]}, 201)["id"] for n in ("Elder Child", "Younger Child")]
    assert len({admin.get(f"/students/{i}")["guardians"][0]["id"] for i in ids}) == 1
    rolls = [admin.get(f"/students/{i}")["enrolments"][0]["roll_no"] for i in ids]
    assert rolls[1] == rolls[0] + 1


@pytest.mark.parametrize("change", [{"guardians": []}, {"date_of_birth": "2090-01-01"}, {"gender": "unknown"}, {"roll_no": 1}, {"tenant_id": "x"}, {"pen": "12"}])
def test_bad_student_details_are_refused(school, change):
    body = {"full_name": "Bad Data", "gender": "male", "date_of_birth": f"{TODAY.year - 14}-01-01", "section_id": str(school.section), "guardians": [{"full_name": "A Parent", "phone": "+91 50000 44444"}]}
    school.as_("school_admin").post("/students", body | change, 422)


def sheet(*rows):
    book = Workbook()
    book.active.append(["Name", "Gender", "Date of birth", "Class", "Section", "Guardian name", "Guardian phone", "Shoe size"])
    for row in rows:
        book.active.append(row)
    output = io.BytesIO()
    book.save(output)
    return {"file": ("students.xlsx", output.getvalue())}


GOOD = [["Import One", "Girl", "14/05/2012", "Class 9", "B", "Parent One", "+91 50000 55551", 4], ["Import Two", "m", "2012-08-20", "class 9", "b", "Parent Two", "+91 50000 55552", 5]]


def test_import_checks_everything_before_saving(school):
    admin = school.as_("school_admin")
    before = admin.get("/students", page_size=1)["total"]
    bad = admin.post("/students/import?commit=true", files=sheet(GOOD[0], ["", "Girl", "soon", "Class 42", "B", "", "123", 1]))
    problems = bad["errors"][0]
    assert bad["created"] == 0 and problems["row"] == 3 and {"Class", "Name", "Date of birth", "Guardian phone", "Guardian name"} <= set(problems["problems"])
    assert bad["ignored_columns"] == ["Shoe size"]
    preview = admin.post("/students/import", files=sheet(*GOOD))
    assert (preview["valid"], preview["created"]) == (2, 0) and admin.get("/students", page_size=1)["total"] == before
    assert admin.post("/students/import?commit=true", files=sheet(*GOOD))["created"] == 2
    assert admin.get("/students", q="Import One")["items"][0]["section"] == "Class 9 B"
    admin.post("/students/import", status=422, files={"file": ("x.xlsx", b"not a spreadsheet")})
    assert load_workbook(io.BytesIO(admin.get("/students/import/template").content)).active["B1"].value == "Name"


def test_exports_cannot_carry_formulas(school):
    admin = school.as_("school_admin")
    admin.post("/students", {"full_name": '=HYPERLINK("http://evil.example","x")', "gender": "male", "date_of_birth": f"{TODAY.year - 14}-01-01", "guardians": [{"full_name": "@SUM(A1)", "phone": "+91 50000 66666"}]}, 201)
    cells = [c.value for r in load_workbook(io.BytesIO(admin.get("/students/export").content)).active.iter_rows() for c in r if isinstance(c.value, str)]
    assert not [c for c in cells if c.startswith(("=", "@"))] and any("HYPERLINK" in c for c in cells)
    school.as_("teacher").get("/students/export", 403)


def test_plan_limits_stop_new_students_but_keep_old_ones(client):
    from app.core.db import platform_session
    from app.modules.platform.models import Plan, Subscription

    small = School(client, "Small", students=2)
    admin = small.as_("school_admin")
    with platform_session() as db:
        plan = Plan(code=f"tiny-{small.id.hex[:6]}", name="Tiny", student_limit=4, staff_limit=5, storage_mb=1, features=["lms"])
        db.add(plan)
        db.flush()
        db.scalars(select(Subscription).where(Subscription.tenant_id == small.id)).one().plan_id = plan.id
    body = {"full_name": "One Too Many", "gender": "male", "date_of_birth": f"{TODAY.year - 14}-01-01", "guardians": [{"full_name": "A Parent", "phone": "+91 50000 44444"}]}
    assert admin.post("/students", body, 402)["error"]["code"] == "limit_reached"
    admin.post("/students/import?commit=true", status=402, files=sheet(*GOOD))
    admin.post("/employees", {"full_name": "Extra Staff", "gender": "male", "phone": "+91 50000 00009", "joined_on": TODAY.isoformat()}, 402)
    admin.post("/files", status=402, files={"file": ("big.txt", b"a" * 2_000_000)}, data={"kind": "student"})
    assert admin.get("/students")["total"] == 4


def test_a_full_section_takes_no_more(school):
    admin = school.as_("school_admin")
    count = admin.get("/students", section_id=str(school.section_b))["total"]
    admin.patch(f"/academics/sections/{school.section_b}", {"capacity": count})
    assert admin.put(f"/students/{school.students[2]}/section", {"section_id": str(school.section_b)}, 409)["error"]["code"] == "section_full"
    admin.patch(f"/academics/sections/{school.section_b}", {"capacity": 40})
    admin.put(f"/students/{school.students[2]}/section", {"section_id": str(school.section_b)})
    admin.put(f"/students/{school.students[2]}/section", {"section_id": str(school.section)})


def test_transfer_certificate_needs_clear_dues(client, school):
    from app.modules.fees.service import charge, head_for

    admin, student = school.as_("school_admin"), school.students[3]
    with school.db() as db:
        charge(db, None, student, head_for(db, "tuition", "Tuition"), "Extra class", 10_000, TODAY)
    body = {"kind": "transfer", "student_id": str(student), "details": {"reason": "Family is moving"}}
    assert admin.post("/certificates", body, 409)["error"]["code"] == "dues_pending"
    admin.post("/fees/collect", {"student_id": str(student), "amount_paise": 10_000, "mode": "cash", "idempotency_key": "tc-clearance"}, 201)
    certificate = admin.post("/certificates", body, 201)
    admin.post("/certificates", body, 409)
    profile = admin.get(f"/students/{student}")
    assert profile["student"]["status"] == "transferred" and profile["enrolments"][0]["status"] == "left"
    assert admin.get(f"/certificates/{certificate['id']}/pdf").content.startswith(b"%PDF-")
    check = client.get(f"/api/v1/public/verify/{certificate['verify_code']}").json()
    assert check["status"] == "issued" and set(check) == {"title", "number", "name", "issued_on", "status", "school"}
    admin.post(f"/certificates/{certificate['id']}/revoke", {"reason": "Wrong reason printed"})
    assert client.get(f"/api/v1/public/verify/{certificate['verify_code']}").json()["status"] == "revoked"
    admin.get(f"/certificates/{certificate['id']}/pdf", 409)
    assert client.get("/api/v1/public/verify/0000000000000000").status_code == 404


def test_promotion_keeps_history(client):
    place = School(client, "Promotion", students=3)
    admin, start = place.as_("school_admin"), date(TODAY.year if TODAY.month >= 4 else TODAY.year - 1, 4, 1)
    following = admin.post("/academics/years", {"name": "Next year", "starts_on": f"{start.year + 1}-04-01", "ends_on": f"{start.year + 2}-03-31"}, 201)
    section, target = str(place.sections[10, "A"]), str(place.sections[9, "A"])
    suggestions = admin.get(f"/promotions/{section}")
    assert {s["suggestion"] for s in suggestions} == {"review"}
    decide = lambda *d: {"to_year_id": following["id"], "section_id": section, "decisions": list(d)}  # noqa: E731
    first, second, third = (str(s) for s in place.students)
    admin.post("/promotions", decide({"student_id": first, "action": "promote", "section_id": target}), 422)
    admin.post("/promotions", decide({"student_id": first, "action": "promote"}), 422)
    done = admin.post("/promotions", decide({"student_id": first, "action": "graduate"}, {"student_id": second, "action": "retain", "section_id": section}))
    assert done == {"promote": 0, "retain": 1, "graduate": 1}
    admin.post("/promotions", decide({"student_id": first, "action": "graduate"}), 409)
    with place.db() as db:
        rows = {(str(e.student_id), str(e.academic_year_id)): e.status for e in db.scalars(select(Enrolment))}
        assert rows[second, str(place.year)] == "retained" and rows[second, following["id"]] == "enrolled" and rows[third, str(place.year)] == "enrolled"
        assert db.scalar(select(AcademicYear.id).where(AcademicYear.is_current)) == place.year
    place.as_("teacher").post("/promotions", decide({"student_id": third, "action": "graduate"}), 403)


def test_optional_subjects(school):
    admin = school.as_("school_admin")
    admin.put("/academics/optional-subjects", {"student_id": str(school.students[0]), "class_subject_ids": [str(school.year)]}, 422)


def test_udise_check(school):
    data = school.as_("school_admin").get("/students-udise/check")
    assert data["missing"]["PEN"] == data["total"] and data["complete"] == 0


def test_registers_create_change_export_and_delete(client):
    from tests.world import fill_registers

    place = School(client, "Registers", students=2)
    made = fill_registers(place)
    assert place.unfilled == {} and len(made) > 45
    for key, record in made.items():
        api, path = place.as_(record["label"]), record["path"]
        actions, texts = record["meta"]["actions"], [f["name"] for f in record["meta"]["fields"] if f["editable"] and f["kind"] == "text" and not f.get("reference")]
        assert record["id"] in {r["id"] for r in api.get(path, page_size=200)["items"]}, key
        assert api.get(f"{path}/export").content[:2] == b"PK", key
        assert api.get(f"{path}/export", format="csv").content[:3] == b"\xef\xbb\xbf", key
        if "update" in actions and texts:
            assert api.patch(f"{path}/{record['id']}", {texts[0]: "Changed"}, None).status_code in (200, 409), key
        api.post(path, {"no_such_field": 1}, 422)
    # Newest first, because deleting a parent record also removes what belongs to it.
    for key, record in reversed(made.items()):
        if "delete" in record["meta"]["actions"]:
            assert place.as_(record["label"]).call("DELETE", f"{record['path']}/{record['id']}", None).status_code in (204, 409), key
