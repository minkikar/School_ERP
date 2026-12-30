"""Library, transport, stock, hostel, canteen, front desk, events and welfare."""

from datetime import timedelta

import pytest

from tests.world import TODAY, School


@pytest.fixture(scope="module")
def place(client):
    return School(client, "Departments", students=5)


def test_library(place):
    desk, (a, b) = place.as_("librarian"), place.students[:2]
    book = desk.post("/library/books", {"title": "Malgudi Days", "author": "R. K. Narayan"}, 201)["id"]
    copies = [c["accession_no"] for c in desk.post(f"/library/books/{book}/copies", {"count": 1, "price_paise": 25_000}, 201)]
    issue = lambda who, copy, status=201: desk.post("/library/issue", {"accession_no": copy, "student_id": str(who)}, status)  # noqa: E731
    loan = issue(a, copies[0].lower())
    issue(b, copies[0], 409)
    issue(b, "NO-SUCH", 404)
    desk.post("/library/issue", {"accession_no": copies[0]}, 422)
    place.as_("student2").post(f"/family/{b}/library/{book}/reserve", status=201)
    place.as_("student2").post(f"/family/{b}/library/{book}/reserve", status=409)
    desk.post(f"/library/loans/{loan['id']}/renew", status=409)
    with place.db() as db:
        from uuid import UUID

        from app.modules.library.models import Loan

        db.get_one(Loan, UUID(loan["id"])).due_on = TODAY - timedelta(days=3)
    assert desk.get("/library/loans", state="overdue")[0]["fine_due_paise"] == 600
    back = desk.post(f"/library/loans/{loan['id']}/return", {})
    assert back["fine_paise"] == 600 and not back["fine_paid"]
    desk.post(f"/library/loans/{loan['id']}/return", {}, 409)
    desk.post(f"/library/loans/{loan['id']}/fine-paid")
    # The copy is held for the person who was waiting.
    issue(a, copies[0], 409)
    second = issue(b, copies[0])
    lost = desk.post(f"/library/loans/{second['id']}/return", {"condition": "lost"})
    assert lost["fine_paise"] == 25_000
    issue(a, copies[0], 409)
    more = [c["accession_no"] for c in desk.post(f"/library/books/{book}/copies", {"count": 3}, 201)]
    issue(a, more[0])
    issue(a, more[1])
    assert issue(a, more[2], 409)["error"]["code"] == "limit_reached"
    assert desk.get("/library/summary")["on_loan"] == 2


def test_transport_seats_and_billing(place):
    desk, admin, (a, b, c) = place.as_("transport_manager"), place.as_("school_admin"), place.students[:3]
    bus = desk.post("/transport/vehicles", {"registration_no": "MH 12 TEST 1", "name": "Bus 1", "seats": 2}, 201)["id"]
    route, other = (desk.post("/transport/routes", {"name": n, "vehicle_id": bus}, 201)["id"] for n in ("North", "South"))
    stop, far = desk.post("/transport/stops", {"route_id": route, "name": "Market", "monthly_fee_paise": 150_000}, 201)["id"], desk.post("/transport/stops", {"route_id": other, "name": "Lake"}, 201)["id"]
    seat = lambda s, status=201, **x: desk.post("/transport/allocations", {"student_id": str(s), "route_id": route, "stop_id": stop} | x, status)  # noqa: E731
    seat(a, 422, stop_id=far)
    seat(a, starts_on=(TODAY - timedelta(days=60)).isoformat())
    seat(b)
    assert seat(c, 409)["error"]["code"] == "route_full"
    seat(a, starts_on=(TODAY - timedelta(days=60)).isoformat())
    bill = {"month": TODAY.replace(day=1).isoformat(), "due_on": TODAY.isoformat()}
    desk.post("/transport/bill", bill)
    assert admin.post("/transport/bill", bill) == {"issued": 0}
    assert place.as_("parent").get(f"/family/{a}/transport")["stop"] == "Market"
    assert any(i["title"].startswith("Transport") for i in place.as_("parent").get(f"/family/{a}/fees")["invoices"])
    desk.delete(f"/transport/stops/{stop}", 409)
    desk.post("/transport/documents", {"vehicle_id": bus, "kind": "insurance", "expires_on": (TODAY - timedelta(days=1)).isoformat()}, 201)
    assert desk.get("/transport/alerts")[0]["late"]


def test_stock_and_purchasing(place):
    desk, principal = place.as_("inventory_manager"), place.as_("principal")
    item = desk.post("/inventory/items", {"code": "CHALK", "name": "Chalk", "unit": "box", "reorder_level": 5}, 201)["id"]
    desk.patch(f"/inventory/items/{item}", {"on_hand": 999}, 422)
    move = lambda kind, n, status=201, **x: desk.post("/inventory/movements", {"item_id": item, "kind": kind, "quantity": n} | x, status)  # noqa: E731
    asked = desk.post("/inventory/requests", {"item_id": item, "quantity": 20, "reason": "Term start"}, 201)
    desk.post(f"/inventory/requests/{asked['id']}/decide", {"approve": True}, 403)
    principal.post(f"/inventory/requests/{asked['id']}/decide", {"approve": True})
    supplier = desk.post("/inventory/suppliers", {"name": "Paper House"}, 201)["id"]
    order = desk.post("/inventory/orders", {"supplier_id": supplier, "lines": [{"item_id": item, "quantity": 20, "unit_paise": 5_000}]}, 201)
    assert order["total_paise"] == 100_000
    line = desk.get("/inventory/orders")[0]["lines"][0]["id"]
    assert desk.post(f"/inventory/orders/{order['id']}/receive", {"lines": {line: 12}})["status"] == "partially_received"
    desk.post(f"/inventory/orders/{order['id']}/receive", {"lines": {line: 9}}, 422)
    desk.post(f"/inventory/orders/{order['id']}/cancel", status=409)
    assert desk.post(f"/inventory/orders/{order['id']}/receive", {"lines": {line: 8}})["status"] == "received"
    move("issued", 16, 422)
    assert move("issued", 16, issued_to="Class 9")["balance"] == 4
    assert move("issued", 5, 409, issued_to="Class 9")["error"]["code"] == "not_enough_stock"
    assert desk.get("/inventory/summary")["low_stock"][0]["code"] == "CHALK"
    desk.delete(f"/inventory/items/{item}", 409)


def test_hostel(place):
    desk, (girl, boy) = place.as_("hostel_warden"), place.students[:2]
    house = desk.post("/hostel/hostels", {"name": "Kaveri", "kind": "girls", "monthly_fee_paise": 800_000}, 201)["id"]
    assert desk.post("/hostel/rooms/bulk", {"hostel_id": house, "names": ["101", "102"], "beds": 2}, 201) == {"rooms": 2, "beds": 4}
    beds = [b["id"] for r in desk.get("/hostel/overview")[0]["rooms"] for b in r["beds"]]
    desk.post("/hostel/allocations", {"student_id": str(boy), "bed_id": beds[0]}, 409)
    desk.post("/hostel/allocations", {"student_id": str(girl), "bed_id": beds[0]}, 201)
    desk.post("/hostel/allocations", {"student_id": str(place.students[2]), "bed_id": beds[0]}, 409)
    desk.post("/hostel/allocations", {"student_id": str(girl), "bed_id": beds[3]}, 201)
    assert desk.get("/hostel/overview")[0]["occupied"] == 1
    night = {"hostel_id": house, "date": TODAY.isoformat(), "rows": [{"student_id": str(girl), "status": "absent"}]}
    assert desk.post("/hostel/night", night)["alerts"] == 1 and desk.post("/hostel/night", night)["alerts"] == 0
    leave = {"student_id": str(girl), "leaves_at": "2027-01-05T10:00:00Z", "returns_at": "2027-01-04T10:00:00Z", "destination": "Home"}
    desk.post("/hostel/leaves", leave, 422)
    desk.post("/hostel/leaves", leave | {"student_id": str(boy), "returns_at": "2027-01-07T10:00:00Z"}, 422)
    asked = desk.post("/hostel/leaves", leave | {"returns_at": "2027-01-07T10:00:00Z"}, 201)["id"]
    desk.post(f"/hostel/leaves/{asked}/move", {"status": "out"}, 409)
    for step in ("approved", "out", "returned"):
        desk.post(f"/hostel/leaves/{asked}/move", {"status": step})


def test_canteen_balance(place):
    desk, child = place.as_("inventory_manager"), str(place.students[0])
    stock = desk.post("/inventory/items", {"code": "JUICE", "name": "Juice", "unit": "piece"}, 201)["id"]
    desk.post("/inventory/movements", {"item_id": stock, "kind": "received", "quantity": 3}, 201)
    juice = desk.post("/canteen/items", {"name": "Juice", "kind": "drink", "price_paise": 2_000, "stock_item_id": stock}, 201)["id"]
    sell = lambda n, status=201: desk.post("/canteen/sales", {"student_id": child, "paid_by": "balance", "lines": [{"item_id": juice, "quantity": n}]}, status)  # noqa: E731
    assert sell(1, 409)["error"]["code"] == "low_balance"
    assert desk.post("/canteen/top-up", {"student_id": child, "amount_paise": 10_000}, 201)["balance_paise"] == 10_000
    assert sell(2)["balance_paise"] == 6_000
    assert sell(2, 409)["error"]["code"] == "not_enough_stock"
    assert desk.get(f"/canteen/students/{child}")["balance_paise"] == 6_000
    desk.post("/canteen/sales", {"paid_by": "balance", "lines": [{"item_id": juice, "quantity": 1}]}, 422)


def test_a_stranger_cannot_collect_a_child(place):
    desk, child = place.as_("receptionist"), str(place.students[0])
    allowed = desk.get(f"/front-office/pickup/{child}")[0]["name"]
    body = {"student_id": child, "reason": "Doctor's visit", "collected_by": "Some Stranger"}
    assert desk.post("/front-office/gate-passes", body, 409)["error"]["code"] == "not_approved"
    made = desk.post("/front-office/gate-passes", body | {"collected_by": allowed}, 201)
    desk.post(f"/front-office/gate-passes/{made['id']}/use")
    desk.post(f"/front-office/gate-passes/{made['id']}/use", status=409)
    assert any("has left school" in n["title"] for n in place.as_("parent").get("/notifications")["items"])
    guest = desk.post("/front-office/visitors", {"full_name": "A Visitor", "phone": "+91 50000 00000", "arrived_at": f"{TODAY}T05:00:00Z"}, 201)
    assert desk.get("/front-office/today")["inside"]
    desk.post(f"/front-office/visitors/{guest['id']}/leave")
    desk.post(f"/front-office/visitors/{guest['id']}/leave", status=409)


def test_event_places_and_consent(place):
    admin, student, parent, child = place.as_("school_admin"), place.as_("student"), place.as_("parent"), place.students[0]
    event = admin.post("/events", {"title": "Trek", "kind": "trip", "starts_at": "2027-02-01T03:00:00Z", "ends_at": "2027-02-01T12:00:00Z", "capacity": 1, "needs_consent": True}, 201)["id"]
    parent.post(f"/family/{child}/events/{event}/join", status=404)
    admin.post(f"/events/{event}/publish")
    student.post(f"/family/{child}/events/{event}/join", status=403)
    parent.post(f"/family/{child}/events/{event}/join", status=201)
    assert place.as_("parent2").post(f"/family/{place.students[1]}/events/{event}/join", status=409)["error"]["code"] == "event_full"


def test_conduct_and_counselling_stay_private(place):
    teacher, counsellor, parent, admin, child = place.as_("teacher"), place.as_("counsellor"), place.as_("parent"), place.as_("school_admin"), place.students[0]
    incident = teacher.post("/incidents", {"student_id": str(child), "happened_on": TODAY.isoformat(), "category": "behaviour", "description": "Shouted in class"}, 201)["id"]
    teacher.post("/incidents", {"student_id": str(place.students_b[0]), "happened_on": TODAY.isoformat(), "description": "Not my student"}, 404)
    assert place.as_("teacher2").get("/incidents")["total"] == 0
    assert parent.get(f"/family/{child}/conduct")["incidents"] == []
    teacher.post("/disciplinary-actions", {"incident_id": incident, "kind": "suspension", "from_date": TODAY.isoformat()}, 403)
    teacher.post(f"/incidents/{incident}/inform-parent")
    assert parent.get(f"/family/{child}/conduct")["incidents"][0]["description"] == "Shouted in class"
    note = next(n for n in parent.get("/notifications")["items"] if "talk to you" in n["title"])
    assert "Shouted" not in note["body"]
    counsellor.post("/counselling", {"student_id": str(child), "scheduled_at": "2027-01-10T05:00:00Z", "reason": "Exam stress", "notes_confidential": "PRIVATE-NOTE", "inform_parent": True}, 201)
    shared = parent.get(f"/family/{child}/conduct")
    assert len(shared["appointments"]) == 1 and "PRIVATE" not in str(shared) and "stress" not in str(shared)
    for text in (admin.get(f"/students/{child}"), admin.get(f"/privacy/students/{child}/export"), admin.get("/audit", page_size=100)):
        assert "PRIVATE-NOTE" not in str(text)
    admin.get("/counselling", 403)
