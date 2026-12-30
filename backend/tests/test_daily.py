"""Attendance and the timetable."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.modules.communication.models import Delivery, Notification
from tests.world import TODAY, School


@pytest.fixture(scope="module")
def place(client):
    school = School(client, "Daily School")
    # Every weekday is open, so the tests don't depend on the day they run.
    school.as_("school_admin").patch("/school/settings", {"working_weekdays": [0, 1, 2, 3, 4, 5, 6], "channels": {"email": True, "sms": True}})
    return school


def roll(school, *marks, day=TODAY, section=None):
    return {"section_id": str(section or school.section), "date": day.isoformat(), "marks": [{"student_id": str(s), "status": m} for s, m in marks]}


def test_only_exceptions_are_sent_and_only_new_absences_alert(place):
    teacher, (a, b, c, _) = place.as_("teacher"), place.students
    sheet = teacher.get("/attendance/sheet", section_id=str(place.section))
    assert not sheet["marked"] and sheet["editable"] and {s["status"] for s in sheet["students"]} == {"present"}
    first = teacher.post("/attendance/sheet", roll(place, (a, "absent"), (b, "late")))
    assert first["counts"] == {"present": 2, "absent": 1, "late": 1, "half_day": 0, "leave": 0} and first["alerts"] == 1
    second = teacher.post("/attendance/sheet", roll(place, (a, "absent"), (c, "absent")))
    assert second["alerts"] == 1 and second["counts"]["absent"] == 2
    with place.db() as db:
        alerts = db.scalars(select(Notification).where(Notification.kind == "absence")).all()
        assert len(alerts) == 1 and str(a) == str(alerts[0].student_id)
        # The third child's guardian has no account, so they get an SMS instead of an in-app notice.
        assert {x.channel for x in db.scalars(select(Delivery).where(Delivery.notification_id.is_(None)))} == {"sms"}
    assert place.as_("parent").get(f"/family/{a}/home")["today"] == "absent"
    assert teacher.get("/attendance/day")[0]["absent"] == 2


def test_dates_that_cannot_be_marked(place):
    teacher, admin = place.as_("teacher"), place.as_("school_admin")
    teacher.post("/attendance/sheet", roll(place, day=TODAY + timedelta(days=1)), 409)
    teacher.post("/attendance/sheet", roll(place, day=TODAY - timedelta(days=5)), 409)
    admin.post("/attendance/sheet", roll(place, day=TODAY - timedelta(days=5)))
    admin.post("/academics/calendar", {"academic_year_id": str(place.year), "title": "Holiday", "kind": "holiday", "starts_on": (TODAY - timedelta(days=1)).isoformat(), "ends_on": (TODAY - timedelta(days=1)).isoformat()}, 201)
    assert "holiday" in teacher.post("/attendance/sheet", roll(place, day=TODAY - timedelta(days=1)), 409)["error"]["message"]


def test_a_correction_needs_someone_else(place):
    teacher, principal, day = place.as_("teacher"), place.as_("principal"), TODAY - timedelta(days=5)
    record = teacher.get("/attendance/sheet", section_id=str(place.section), on=day.isoformat())["students"][0]
    asked = teacher.post("/attendance/corrections", {"record_id": record["record_id"], "new_status": "absent", "reason": "Marked by mistake"}, 201)
    teacher.post("/attendance/corrections", {"record_id": record["record_id"], "new_status": "late", "reason": "Second request"}, 409)
    teacher.post(f"/attendance/corrections/{asked['id']}/decide", {"approve": True}, 403)
    principal.post(f"/attendance/corrections/{asked['id']}/decide", {"approve": True})
    assert teacher.get("/attendance/sheet", section_id=str(place.section), on=day.isoformat())["students"][0]["status"] == "absent"
    own = principal.post("/attendance/corrections", {"record_id": record["record_id"], "new_status": "present", "reason": "Asking for myself"}, 201)
    principal.post(f"/attendance/corrections/{own['id']}/decide", {"approve": True}, 403)


def test_leave_from_request_to_register(place):
    parent, teacher, child = place.as_("parent"), place.as_("teacher"), place.students[0]
    body = {"from_date": TODAY.isoformat(), "to_date": (TODAY + timedelta(days=2)).isoformat(), "reason": "Fever"}
    asked = parent.post(f"/family/{child}/leave", body, 201)
    parent.post(f"/family/{child}/leave", body, 409)
    parent.post(f"/family/{child}/leave", body | {"to_date": (TODAY - timedelta(days=1)).isoformat()}, 422)
    place.as_("teacher2").post(f"/attendance/leave/{asked['id']}/decide", {"approve": True}, 404)
    teacher.post(f"/attendance/leave/{asked['id']}/decide", {"approve": True, "note": "Get well soon"})
    today = next(s for s in teacher.get("/attendance/sheet", section_id=str(place.section))["students"] if s["id"] == str(child))
    assert today["status"] == "leave"
    assert parent.get(f"/family/{child}/attendance")["leaves"][0]["status"] == "approved"


def test_percentages_register_and_shortage(place):
    admin = place.as_("school_admin")
    register = admin.get("/attendance/register", section_id=str(place.section), month=TODAY.isoformat())
    assert TODAY.isoformat() in register["marked_days"]
    assert admin.get("/attendance/register/export", section_id=str(place.section), month=TODAY.isoformat()).content[:2] == b"PK"
    low = {r["id"]: r["percent"] for r in admin.get("/attendance/shortage", below=75)}
    assert low[str(place.students[0])] == 0.0 and low[str(place.students[2])] == 50.0 and str(place.students[1]) not in low


# Timetable -----------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def draft(place):
    return place.as_("school_admin").post("/timetables", {"name": "Main"}, 201)["id"]


@pytest.fixture(scope="module")
def periods(place):
    return [p["id"] for p in place.as_("school_admin").get("/periods")["items"] if not p["is_break"]]


def slot(place, period, **change):
    return {"section_id": str(place.section), "weekday": 0, "period_id": period, "subject_id": str(place.subjects["MAT"]), "employee_id": str(place.employees["teacher"])} | change


def test_clashes_are_explained(place, draft, periods):
    admin = place.as_("school_admin")
    room = admin.post("/academics/rooms", {"name": "Room 1"}, 201)["id"]
    admin.put(f"/timetables/{draft}/slot", slot(place, periods[0], room_id=room))
    clash = admin.put(f"/timetables/{draft}/slot", slot(place, periods[0], section_id=str(place.section_b)), 409)
    assert clash["error"]["code"] == "teacher_clash" and "Class 10 A" in clash["error"]["message"]
    other = str(place.employees["teacher2"])
    assert admin.put(f"/timetables/{draft}/slot", slot(place, periods[0], section_id=str(place.section_b), employee_id=other, room_id=room), 409)["error"]["code"] == "room_clash"
    admin.put(f"/timetables/{draft}/slot", slot(place, periods[0], subject_id=str(place.subjects["ENG"])))
    break_id = next(p["id"] for p in admin.get("/periods")["items"] if p["is_break"])
    admin.put(f"/timetables/{draft}/slot", slot(place, break_id), 422)
    admin.post("/periods", {"name": "Overlap", "position": 50, "starts_at": "08:10", "ends_at": "08:30"}, 409)


def test_automatic_filling_never_clashes(place, draft, periods):
    admin = place.as_("school_admin")
    result = admin.post(f"/timetables/{draft}/fill", {"weekdays": [0, 1, 2, 3, 4, 5]})
    assert result["added"] > 60
    seen_section, seen_teacher, per_day = set(), set(), {}
    for section in (place.section, place.section_b):
        for e in admin.get(f"/timetables/{draft}/grid", section_id=str(section))["entries"]:
            at = (e["weekday"], e["period_id"])
            assert (e["section_id"], *at) not in seen_section and (e["employee_id"], *at) not in seen_teacher
            seen_section.add((e["section_id"], *at))
            if e["employee_id"]:
                seen_teacher.add((e["employee_id"], *at))
            per_day[e["section_id"], e["subject_id"], e["weekday"]] = per_day.get((e["section_id"], e["subject_id"], e["weekday"]), 0) + 1
    assert max(per_day.values()) <= 2
    load = [sum(1 for t in seen_teacher if t[0] == str(place.employees[w])) for w in ("teacher", "teacher2")]
    assert max(load) <= 30
    assert isinstance(admin.get(f"/timetables/{draft}/issues"), list)


def test_publishing_and_cover(place, draft):
    admin, teacher, parent, child = place.as_("school_admin"), place.as_("teacher"), place.as_("parent"), place.students[0]
    assert parent.get(f"/family/{child}/timetable")["entries"] == []
    teacher.get(f"/timetables/{draft}/grid", 404, section_id=str(place.section))
    admin.post(f"/timetables/{draft}/publish")
    admin.post(f"/timetables/{draft}/fill", {}, 409)
    assert parent.get(f"/family/{child}/timetable")["entries"]
    assert admin.get(f"/timetables/{draft}/pdf", section_id=str(place.section)).content.startswith(b"%PDF-")
    day = next(date.fromordinal(TODAY.toordinal() + n) for n in range(7) if date.fromordinal(TODAY.toordinal() + n).weekday() < 6 and teacher.get("/timetable/day", on=date.fromordinal(TODAY.toordinal() + n).isoformat()))
    with place.db() as db:
        from app.modules.attendance.models import StaffAttendance

        db.add(StaffAttendance(employee_id=place.employees["teacher"], date=day, status="absent"))
    needed = admin.get("/timetable/cover", on=day.isoformat())
    lesson = next(n for n in needed if n["suggestions"])
    assert str(place.employees["teacher"]) not in {s["id"] for s in lesson["suggestions"]}
    substitute = lesson["suggestions"][0]["id"]
    admin.post("/timetable/cover", {"entry_id": lesson["id"], "date": day.isoformat(), "substitute_id": substitute}, 201)
    same = [n for n in needed if n["period_id"] == lesson["period_id"] and n["id"] != lesson["id"]]
    for other in same:
        admin.post("/timetable/cover", {"entry_id": other["id"], "date": day.isoformat(), "substitute_id": substitute}, 409)
    covered = next(x for x in teacher.get("/timetable/day", on=day.isoformat(), section_id=str(place.section)) if x["id"] == lesson["id"]) if lesson["section_id"] == str(place.section) else {"is_substitution": True}
    assert covered["is_substitution"]
    fresh = admin.post("/timetables", {"name": "Second", "copy_from": draft}, 201)
    admin.post(f"/timetables/{fresh['id']}/publish")
    assert {t["status"] for t in admin.get("/timetables")} == {"archived", "published"}


def test_syllabus_and_lesson_plans(place):
    admin, teacher, coordinator = place.as_("school_admin"), place.as_("teacher"), place.as_("principal")
    link = next(c for c in admin.get(f"/academics/classes/{place.classes[10]}/subjects") if c["code"] == "MAT")
    units = [admin.post("/academics/syllabus-units", {"class_subject_id": link["class_subject_id"], "title": t, "planned_periods": p, "position": n}, 201)["id"] for n, (t, p) in enumerate((("Algebra", 30), ("Geometry", 10)))]
    teacher.put(f"/academics/syllabus/{units[0]}/progress", {"section_id": str(place.section), "status": "completed"}, 204)
    place.as_("teacher2").put(f"/academics/syllabus/{units[0]}/progress", {"section_id": str(place.section), "status": "completed"}, 403)
    assert teacher.get("/academics/syllabus", section_id=str(place.section), subject_id=str(place.subjects["MAT"]))["percent"] == 75
    plan = {"academic_year_id": str(place.year), "employee_id": str(place.employees["teacher"]), "section_id": str(place.section), "subject_id": str(place.subjects["MAT"]), "week_start": TODAY.isoformat(), "title": "Week 1"}
    teacher.post("/academics/lesson-plans", plan | {"status": "approved"}, 403)
    made = teacher.post("/academics/lesson-plans", plan | {"status": "submitted"}, 201)
    assert place.as_("teacher2").get("/academics/lesson-plans")["total"] == 0
    coordinator.post(f"/academics/lesson-plans/{made['id']}/review", {"decision": "returned"}, 422)
    assert coordinator.post(f"/academics/lesson-plans/{made['id']}/review", {"decision": "approved"})["status"] == "approved"
