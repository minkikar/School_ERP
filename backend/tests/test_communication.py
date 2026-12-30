"""Circulars, messages, complaints, privacy, home pages, reports and documents."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.export import render_pdf
from app.integrations.messaging import messenger
from app.jobs import send_batch
from app.modules.communication.announcements import publish_due
from app.modules.communication.complaints import escalate_overdue
from app.modules.communication.models import Announcement, Complaint, Delivery
from app.modules.reports.router import REPORTS
from tests.world import STAFF, TODAY, School


@pytest.fixture(scope="module")
def talk(client):
    return School(client, "Talking School")


def circular(**change):
    return {"title": "Sports day", "body": "Wear white shoes.", "audience": {"audience": ["parents", "students"]}, "channels": ["email", "sms"]} | change


def test_circulars_are_approved_and_reach_the_right_people(talk):
    teacher, principal = talk.as_("teacher"), talk.as_("principal")
    teacher.post("/announcements", circular(), 422)
    teacher.post("/announcements", circular(audience={"audience": ["staff"], "section_ids": [str(talk.section)]}), 422)
    mine = teacher.post("/announcements", circular(audience={"audience": ["parents", "students"], "section_ids": [str(talk.section)]}), 201)
    assert teacher.post(f"/announcements/{mine['id']}/submit")["status"] == "pending"
    teacher.post(f"/announcements/{mine['id']}/decide", {"approve": True}, 403)
    principal.post(f"/announcements/{mine['id']}/decide", {"approve": False}, 422)
    principal.post(f"/announcements/{mine['id']}/decide", {"approve": False, "note": "Add the time"})
    teacher.put(f"/announcements/{mine['id']}", circular(title="Sports day, 9 am", audience={"audience": ["parents", "students"], "section_ids": [str(talk.section)]}))
    teacher.post(f"/announcements/{mine['id']}/submit")
    sent = principal.post(f"/announcements/{mine['id']}/decide", {"approve": True})
    assert sent["status"] == "published" and sent["recipients"] >= 4
    titles = lambda who: [n["title"] for n in talk.as_(who).get("/notifications")["items"]]  # noqa: E731
    assert "Sports day, 9 am" in titles("parent") and "Sports day, 9 am" in titles("student") and "Sports day, 9 am" not in titles("parent_b")
    with talk.db() as db:
        channels = {d.channel for d in db.scalars(select(Delivery).where(Delivery.subject == "Sports day, 9 am"))}
    assert channels == {"email"}  # the school hasn't switched SMS on


def test_scheduled_circulars_wait_for_their_time(talk):
    principal = talk.as_("principal")
    later = principal.post("/announcements", circular(title="Next week", publish_at=f"{TODAY + timedelta(days=7)}T04:00:00Z"), 201)
    assert principal.post(f"/announcements/{later['id']}/submit")["status"] == "scheduled"
    with talk.db() as db:
        assert publish_due(db) == 0
        db.get_one(Announcement, uuid.UUID(later["id"])).publish_at = None
    with talk.db() as db:
        row = db.get_one(Announcement, uuid.UUID(later["id"]))
        from datetime import UTC, datetime

        row.publish_at = datetime.now(UTC) - timedelta(minutes=1)
    with talk.db() as db:
        assert publish_due(db) == 1


def test_delivery_is_real_for_email_and_simulated_for_sms(talk, monkeypatch):
    talk.as_("school_admin").patch("/school/settings", {"channels": {"email": True, "sms": True}})
    with talk.db() as db:
        from app.modules.communication.service import notify

        db.add(Delivery(channel="sms", recipient="+91 50000 00000", body="Hello"))
        notify(db, [talk.users["teacher"]["user"]], "announcement", "Direct test", "Body")
    while send_batch(talk.id):
        pass
    with talk.db() as db:
        states = {(d.channel, d.status, d.provider) for d in db.scalars(select(Delivery))}
    assert ("email", "sent", "smtp") in states and ("sms", "simulated", "local-sms") in states and not [s for s in states if s[0] == "sms" and s[1] == "sent"]
    monkeypatch.setattr("app.integrations.messaging.settings.sms_provider", "somebody")
    assert messenger("sms").send("+91", "", "x").status == "failed"


def test_preferences(talk):
    parent = talk.as_("parent")
    parent.put("/notifications/preferences", {"kind": "announcement", "channels": []}, 204)
    parent.put("/notifications/preferences", {"kind": "nonsense", "channels": []}, 422)
    with talk.db() as db:
        from app.modules.communication.service import notify

        before = len(db.scalars(select(Delivery)).all())
        assert notify(db, [talk.users["parent"]["user"]], "announcement", "Quiet") == 1
        assert len(db.scalars(select(Delivery)).all()) == before
    parent.post("/notifications/read", status=204)
    assert parent.get("/notifications")["unread"] == 0


def test_messages_between_a_parent_and_a_teacher(talk):
    parent, teacher, child = talk.as_("parent"), talk.as_("teacher"), str(talk.students[0])
    contacts = parent.get("/conversations/contacts")
    assert {c["employee_id"] for c in contacts} == {str(talk.employees["teacher"])}
    parent.post("/conversations", {"student_id": child, "employee_id": str(talk.employees["teacher2"]), "body": "Hello"}, 403)
    thread = parent.post("/conversations", {"student_id": child, "employee_id": str(talk.employees["teacher"]), "body": "How is she doing?"}, 201)["id"]
    assert teacher.get("/conversations")[0]["unread"]
    teacher.post(f"/conversations/{thread}/messages", {"body": "Very well."}, 201)
    assert [m["body"] for m in parent.get(f"/conversations/{thread}")["messages"]] == ["How is she doing?", "Very well."]
    for stranger in ("parent_b", "teacher2"):
        talk.as_(stranger).get(f"/conversations/{thread}", 404)
    talk.as_("student").get("/conversations", 403)
    assert "How is she" not in str(teacher.get("/notifications"))


def test_complaints_have_an_owner_and_a_deadline(talk):
    parent, desk, child = talk.as_("parent"), talk.as_("receptionist"), talk.students[0]
    made = parent.post(f"/family/{child}/complaints", {"category": "safety", "subject": "Broken gate", "body": "The gate does not close."}, 201)
    assert made["due_on"] == (TODAY + timedelta(days=1)).isoformat()
    desk.patch(f"/complaints/{made['id']}", {"assigned_to": str(talk.employees["receptionist"]), "note": "Internal note", "is_internal": True})
    desk.patch(f"/complaints/{made['id']}", {"status": "resolved"}, 409)
    with talk.db() as db:
        assert escalate_overdue(db, TODAY + timedelta(days=3)) == 1 and escalate_overdue(db, TODAY + timedelta(days=3)) == 0
        assert db.get_one(Complaint, uuid.UUID(made["id"])).escalated_at
    desk.patch(f"/complaints/{made['id']}", {"status": "resolved", "resolution": "Repaired the hinge", "note": "Fixed today"})
    seen = parent.get(f"/family/{child}/complaints")[0]
    assert seen["status"] == "resolved" and [u["body"] for u in seen["updates"]] == ["Fixed today"]


def test_meeting_slots_are_booked_once(talk):
    admin, parent, child = talk.as_("school_admin"), talk.as_("parent"), talk.students[0]
    made = admin.post("/meetings", {"title": "Parents' day", "held_on": (TODAY + timedelta(days=5)).isoformat(), "class_ids": [str(talk.classes[10])], "starts_at": "09:00", "ends_at": "10:00", "minutes": 15}, 201)
    assert made["slots"] == 8
    teacher = parent.get(f"/family/{child}/meetings")[0]["teachers"][0]
    slot = teacher["free"][0]["id"]
    parent.post(f"/family/{child}/meetings/{slot}/book")
    assert talk.as_("parent2").post(f"/family/{talk.students[1]}/meetings/{slot}/book", status=409)["error"]["code"] == "slot_taken"
    parent.post(f"/family/{child}/meetings/{teacher['free'][1]['id']}/book")
    after = parent.get(f"/family/{child}/meetings")[0]["teachers"][0]
    assert after["booked"]["id"] == teacher["free"][1]["id"] and len(after["free"]) == 3


def test_privacy_requests_and_erasure(talk):
    parent, admin, child = talk.as_("parent"), talk.as_("school_admin"), talk.students[0]
    parent.post(f"/family/{child}/privacy/consent", {"purpose": "photographs", "given": True}, 204)
    parent.post(f"/family/{child}/privacy/consent", {"purpose": "photographs", "given": False}, 204)
    assert parent.get(f"/family/{child}/privacy")["consents"] == [c for c in parent.get(f"/family/{child}/privacy")["consents"] if not c["given"]]
    asked = parent.post(f"/family/{child}/privacy/requests", {"kind": "access", "details": "Please send everything"}, 201)
    parent.post(f"/family/{child}/privacy/requests", {"kind": "access", "details": "Please send everything"}, 422)
    admin.post(f"/privacy/requests/{asked['id']}/answer", {"status": "completed"}, 422)
    admin.post(f"/privacy/requests/{asked['id']}/answer", {"status": "completed", "response": "Sent today"})
    assert admin.get(f"/privacy/students/{child}/export")["student"]["admission_no"]
    admin.post(f"/privacy/students/{child}/erase", {"reason": "Family asked for it"}, 409)
    leaver = talk.students[3]
    admin.patch(f"/students/{leaver}", {"address": "Secret Street", "phone": "+91 50000 12121"})
    admin.post(f"/students/{leaver}/leave-school", {"status": "withdrawn", "on": TODAY.isoformat(), "reason": "Moved away"}, 204)
    admin.post(f"/privacy/students/{leaver}/erase", {"reason": "Family asked for it"}, 204)
    record = admin.get(f"/students/{leaver}")
    assert record["student"]["phone"] is None and "Secret Street" not in str(record) and record["guardians"][0]["phone"] == "erased"


# Dashboards, reports and documents -------------------------------------------------------------------------------

def test_every_role_has_a_working_home_page(talk):
    portals = {}
    for role in STAFF:
        api = talk.as_(role)
        portals[role] = api.get("/auth/me")["portal"]
        api.get("/dashboard")
        api.get("/approvals")
        api.get("/meta/resources")
        api.get("/notifications")
    assert len(set(portals.values())) == len(STAFF)


@pytest.mark.parametrize("key", REPORTS)
def test_reports_open_and_export(talk, key):
    admin = talk.as_("school_admin")
    report = admin.get(f"/reports/{key}")
    assert all(set(c["key"] for c in report["columns"]) <= set(r) for r in report["rows"])
    assert admin.get(f"/reports/{key}/export").content[:2] == b"PK"
    assert admin.get(f"/reports/{key}/export", format="pdf").content.startswith(b"%PDF-")
    talk.as_("teacher").get(f"/reports/{key}", 404)


def test_documents(talk):
    admin, child = talk.as_("school_admin"), str(talk.students[1])
    for kind in ("bonafide", "character", "participation", "course_completion"):
        made = admin.post("/certificates", {"kind": kind, "student_id": child, "details": {"purpose": "a passport"}}, 201)
        assert admin.get(f"/certificates/{made['id']}/pdf").content.startswith(b"%PDF-")
    made = admin.post("/certificates", {"kind": "experience", "employee_id": str(talk.employees["teacher"])}, 201)
    assert admin.get(f"/certificates/{made['id']}/pdf").content.startswith(b"%PDF-")
    admin.post("/certificates", {"kind": "bonafide"}, 422)
    assert admin.call("POST", "/id-cards", json={"student_ids": [child]}).content.startswith(b"%PDF-")


def test_bulk_documents_run_as_a_job(talk):
    from app import jobs

    admin = talk.as_("school_admin")
    job = admin.post("/document-jobs", {"kind": "id_cards", "section_id": str(talk.section)}, 202)
    assert job["status"] == "queued"
    jobs.run_job.fn(job["id"], str(talk.id))
    done = admin.get(f"/jobs/{job['id']}")
    assert done["status"] == "done" and done["done"] == done["total"] > 0
    link = admin.get(f"/files/{done['file_id']}/link")["url"]
    assert admin.client.get(link).content.startswith(b"%PDF-")
    talk.as_("teacher").get(f"/jobs/{job['id']}", 404)
    failed = admin.post("/document-jobs", {"kind": "report_cards", "section_id": str(talk.section)}, 202)
    jobs.run_job.fn(failed["id"], str(talk.id))
    assert "no report cards" in admin.get(f"/jobs/{failed['id']}")["message"]


def test_pdfs_cannot_open_files_or_addresses(monkeypatch):
    from jinja2 import DictLoader, Environment

    from app.core import export

    opened = []
    monkeypatch.setattr("urllib.request.OpenerDirector.open", lambda *a, **k: opened.append(a) or (_ for _ in ()).throw(OSError("blocked")))
    monkeypatch.setattr(export, "templates", lambda: Environment(loader=DictLoader({"pdf/x.html": "<img src='file:///etc/passwd'><img src='http://169.254.169.254/latest'><p>ok</p>"}), autoescape=True))
    assert render_pdf("x.html").startswith(b"%PDF-") and opened == []
