"""Registration, setup, plans, billing and the platform console."""

import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.db import platform_session
from app.modules.platform import service
from app.modules.platform.models import Plan, Subscription
from app.modules.platform.usage import snapshot
from tests.test_access import login, mails, token_in
from tests.world import TODAY, Api, School, platform_user


def register(client, email, **change):
    return client.post("/api/v1/auth/register", json={"school_name": "Fresh Start School", "your_name": "Rhea Owner", "email": email, "phone": "+91 50000 88888", "password": "Copper-Kettle-88", "city": "Kochi", "state": "Kerala", "board_code": "cisce", "accept_terms": True} | change)


def test_a_new_school_from_registration_to_first_student(client):
    email = f"head{uuid.uuid4().hex[:6]}@school.example"
    assert register(client, email, accept_terms=False).status_code == 422
    assert register(client, email).status_code == 202
    assert login(client, email, "Copper-Kettle-88").json()["error"]["code"] == "email_unverified"
    repeat = register(client, email, school_name="Second Try")
    assert repeat.status_code == 202 and "already have" in mails(email)[-1][0]
    token = token_in(mails(email)[0][1])
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 204
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 410
    api = Api(client, login(client, email, "Copper-Kettle-88").json()["access_token"])
    me = api.get("/auth/me")
    assert me["portal"] == "admin" and me["subscription"]["status"] == "trialing" and not me["school"]["setup_complete"]
    api.post("/setup/complete", status=409)
    api.patch("/school", {"address": "1 Hill Road", "principal_name": "Rhea Owner"})
    start = TODAY.replace(month=4, day=1) if TODAY.month >= 4 else TODAY.replace(year=TODAY.year - 1, month=4, day=1)
    api.post("/setup/year", {"name": "This year", "starts_on": start.isoformat(), "ends_on": (start + timedelta(days=364)).isoformat()}, 201)
    made = api.post("/setup/classes", {"from_level": -2, "to_level": 12, "sections": ["A", "B"]}, 201)
    assert made["classes"] == 15 and made["sections"] == 30
    assert api.post("/setup/classes", {"from_level": -2, "to_level": 12, "sections": ["A", "B"]}, 201) == {"classes": 0, "sections": 0, "subjects": 0}
    assert api.post("/academics/apply-board", {"board_code": "cisce"})["classes"] == 15
    api.post("/setup/defaults", status=201)
    assert {p["origin"]["evidence"] for p in api.get("/academics/policies")} == {"starter", "secondary"}
    teacher = api.post("/employees", {"full_name": "First Teacher", "gender": "female", "phone": "+91 50000 00002", "joined_on": TODAY.isoformat(), "is_teaching": True}, 201)
    assert teacher["employee_no"].startswith("E-")
    section = next(c for c in api.get("/academics/structure") if c["name"] == "Class 10")
    subject = api.get(f"/academics/classes/{section['id']}/subjects")[0]["subject_id"]
    api.put("/setup/teaching", {"section_id": section["sections"][0]["id"], "rows": {subject: teacher["id"]}, "class_teacher_id": teacher["id"]}, 204)
    api.post("/students", {"full_name": "First Student", "gender": "male", "date_of_birth": f"{TODAY.year - 15}-02-02", "section_id": section["sections"][0]["id"], "guardians": [{"full_name": "First Parent", "phone": "+91 50000 00003"}]}, 201)
    api.post("/setup/complete", status=204)
    assert api.get("/auth/me")["school"]["setup_complete"]
    done = {s["key"] for s in api.get("/setup")["steps"] if s["done"]}
    assert {"profile", "board", "year", "classes", "subjects", "staff", "students"} <= done


# Plans and billing ---------------------------------------------------------------------------------------------

def plans(api):
    return {p["code"]: p for p in api.get("/subscription")["plans"]}


def test_features_follow_the_plan(client):
    place = School(client, "Starter School", plan="starter")
    admin, hr = place.as_("school_admin"), place.as_("hr_manager")
    for path in ("/payroll", "/transport/vehicles", "/inventory/items", "/hostel/overview", "/canteen/items"):
        admin.get(path, 403)
    hr.get("/payroll", 403)
    admin.get("/library/books")
    assert admin.patch("/school", {"brand_color": "#123456"}, 402)["error"]["code"] == "upgrade_required"
    admin.post("/campuses", {"name": "Second", "code": "TWO"}, 402)
    available = plans(admin)
    result = admin.post("/subscription/change", {"plan_id": available["professional"]["id"], "cycle": "monthly"})
    assert result["effective"] == "now"
    admin.get("/payroll")
    admin.get("/hostel/overview", 403)
    place.as_("teacher").post("/subscription/change", {"plan_id": available["enterprise"]["id"], "cycle": "monthly"}, 403)


def test_upgrade_credit_downgrade_and_cancellation(client):
    place = School(client, "Billing School", plan="starter")
    admin = place.as_("school_admin")
    available = plans(admin)
    admin.post("/subscription/change", {"plan_id": available["starter"]["id"], "cycle": "monthly"}, 409)
    with platform_session() as db:
        db.scalars(select(Subscription).where(Subscription.tenant_id == place.id)).one().period_start = TODAY - timedelta(days=0)
    up = admin.post("/subscription/change", {"plan_id": available["professional"]["id"], "cycle": "monthly"})
    assert up["credit_paise"] == available["starter"]["monthly_paise"] * 29 // 30
    invoice = admin.get("/subscription")["invoices"][0]
    assert invoice["amount_paise"] == available["professional"]["monthly_paise"] - up["credit_paise"]
    paid = admin.post(f"/subscription/invoices/{invoice['id']}/pay")
    assert paid["is_simulated"] and admin.post(f"/subscription/invoices/{invoice['id']}/pay", status=409)
    down = admin.post("/subscription/change", {"plan_id": available["starter"]["id"], "cycle": "monthly"})
    assert down["effective"] == "period_end" and admin.get("/subscription")["next_plan"] == "Starter"
    admin.get("/payroll")
    admin.post("/subscription/cancel", status=204)
    assert admin.get("/subscription")["subscription"]["cancel_at_period_end"]
    admin.post("/subscription/resume", status=204)


def test_a_subscription_through_grace_to_suspension(client):
    place = School(client, "Late School", plan="starter")
    admin, end = place.as_("school_admin"), TODAY + timedelta(days=29)

    def roll(day):
        with platform_session() as db:
            service.roll_subscriptions(db, day)
        return admin.get("/subscription", None)

    renewed = roll(end + timedelta(days=1)).json()
    assert renewed["subscription"]["status"] == "active" and renewed["invoices"][0]["description"].endswith("renewal")
    with platform_session() as db:
        db.scalars(select(Subscription).where(Subscription.tenant_id == place.id)).one().grace_until = TODAY
    assert roll(TODAY + timedelta(days=1)).json()["subscription"]["status"] == "past_due"
    assert roll(TODAY + timedelta(days=30)).json()["error"]["code"] == "school_suspended"
    owner = platform_user(client)
    for invoice in owner.get(f"/platform/schools/{place.id}")["invoices"]:
        owner.post(f"/platform/invoices/{invoice['id']}/paid", {"method": "bank_transfer", "reference": "NEFT-9"})
    assert admin.get("/subscription")["subscription"]["status"] == "active"


def test_the_owner_controls_prices_without_changing_running_periods(client):
    place, owner = School(client, "Price School", plan="professional"), platform_user(client)
    admin = place.as_("school_admin")
    plan = next(p for p in owner.get("/platform/plans")["plans"] if p["code"] == "professional")
    body = {k: plan[k] for k in ("code", "name", "tagline", "monthly_paise", "annual_paise", "student_limit", "staff_limit", "storage_mb", "features", "trial_days", "is_public", "is_active", "position")}
    platform_user(client, "support").put(f"/platform/plans/{plan['id']}", body, 403)
    owner.put(f"/platform/plans/{plan['id']}", body | {"monthly_paise": 800_000})
    listed = {p["code"]: p for p in client.get("/api/v1/public/plans").json()}
    assert listed["professional"]["monthly_paise"] == 800_000
    assert admin.get("/subscription")["subscription"]["price_paise"] == plan["monthly_paise"]
    owner.put(f"/platform/schools/{place.id}/features", {"features": {"hostel": True, "transport": False}})
    admin.get("/hostel/overview")
    admin.get("/transport/vehicles", 403)
    owner.put(f"/platform/plans/{plan['id']}", body)


def test_platform_console(client):
    place, owner = School(client, "Console School"), platform_user(client)
    place.paid_history()
    snapshot(TODAY)
    snapshot(TODAY)
    board = owner.get("/platform/dashboard")
    with platform_session() as db:
        assert board["mrr_paise"] == service.mrr_paise(db) > 0 and board["arr_paise"] == board["mrr_paise"] * 12
        assert db.scalar(select(Plan.id).limit(1))
    detail = owner.get(f"/platform/schools/{place.id}")
    assert detail["usage"][-1]["students"] == 8 and "Asha" not in str(detail)
    assert owner.get("/platform/schools", q="Console School")["total"] == 1
    ticket = place.as_("teacher").post("/support/tickets", {"subject": "Help me", "body": "How do I mark attendance?"}, 201)
    place.as_("accountant").get(f"/support/tickets/{ticket['id']}", 404)
    owner.post(f"/platform/tickets/{ticket['id']}/reply", {"body": "Internal: check logs", "is_internal": True}, 201)
    owner.post(f"/platform/tickets/{ticket['id']}/reply", {"body": "Open Attendance."}, 201)
    seen = [m["body"] for m in place.as_("teacher").get(f"/support/tickets/{ticket['id']}")["messages"]]
    assert seen == ["How do I mark attendance?", "Open Attendance."]
    owner.post("/platform/notices", {"title": "Maintenance", "body": "Tonight", "starts_at": "2020-01-01T00:00:00Z", "is_published": True}, 201)
    assert place.as_("student").get("/platform-notices")[0]["title"] == "Maintenance"
    assert client.post("/api/v1/public/leads", json={"name": "Someone", "email": "a@b.example", "kind": "demo"}).status_code == 202
    assert owner.get("/platform/leads")[0]["name"] == "Someone"
    system = owner.get("/platform/system")
    assert all(s["ok"] for s in system["services"].values()) and system["migration"]
    member = owner.post("/platform/team", {"email": f"{uuid.uuid4().hex[:6]}@satrika.example", "name": "Support Person", "role": "support"}, 201)
    owner.delete(f"/platform/team/{member['id']}")
