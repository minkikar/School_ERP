"""Money. Every test ends by checking that the ledger and the invoices tell the same story."""

import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.integrations.payments import LocalProvider
from app.modules.academics.models import AcademicYear
from app.modules.fees import service
from app.modules.fees.models import ConcessionType, FeeInvoice, LedgerEntry, Payment, PaymentAllocation, Receipt
from tests.world import TODAY, School


def balanced(school):
    """For every student: ledger balance = unpaid invoices - unused credit."""
    with school.db() as db:
        ledger = dict(db.execute(select(LedgerEntry.student_id, func.sum(LedgerEntry.debit_paise - LedgerEntry.credit_paise)).group_by(LedgerEntry.student_id)).tuples().all())
        owed = dict(db.execute(select(FeeInvoice.student_id, func.sum(FeeInvoice.total_paise - FeeInvoice.paid_paise)).where(FeeInvoice.status != "cancelled").group_by(FeeInvoice.student_id)).tuples().all())
        allocated = dict(db.execute(select(PaymentAllocation.payment_id, func.sum(PaymentAllocation.amount_paise)).group_by(PaymentAllocation.payment_id)).tuples().all())
        credit: dict = {}
        for p in db.scalars(select(Payment).where(Payment.status == "received")):
            credit[p.student_id] = credit.get(p.student_id, 0) + p.amount_paise - p.refunded_paise - int(allocated.get(p.id, 0))
        for student in set(ledger) | set(owed):
            assert int(ledger.get(student, 0)) == int(owed.get(student, 0)) - credit.get(student, 0)


@pytest.fixture(scope="module")
def heads(school):
    return {h["code"]: h["id"] for h in school.as_("accountant").get("/fees/heads", page_size=50)["items"]}


@pytest.fixture(scope="module")
def structure(school, heads):
    api = school.as_("accountant")
    body = {"name": "Class 10", "class_ids": [str(school.classes[10])], "instalments": [
        {"name": "Term 1", "due_on": (TODAY - timedelta(days=40)).isoformat(), "items": [{"head_id": heads["TUI"], "amount_paise": 2_000_000}, {"head_id": heads["ACT"], "amount_paise": 300_000}]},
        {"name": "Term 2", "due_on": (TODAY + timedelta(days=30)).isoformat(), "items": [{"head_id": heads["TUI"], "amount_paise": 2_000_000}]}]}
    made = api.post("/fees/structures", body, 201)
    api.post(f"/fees/structures/{made['id']}/issue", status=409)
    api.post(f"/fees/structures/{made['id']}/activate")
    assert api.post(f"/fees/structures/{made['id']}/issue") == {"issued": 16}
    return made


def pay(school, student, amount, status=201, **extra):
    body = {"student_id": str(student), "amount_paise": amount, "mode": "cash", "idempotency_key": uuid.uuid4().hex} | extra
    return school.as_("accountant").post("/fees/collect", body, status)


def test_issuing_twice_adds_nothing(school, structure):
    api = school.as_("accountant")
    assert api.post(f"/fees/structures/{structure['id']}/issue") == {"issued": 0}
    api.put(f"/fees/structures/{structure['id']}", {"name": "Changed", "class_ids": [str(school.classes[10])], "instalments": [{"name": "X", "due_on": TODAY.isoformat(), "items": [{"head_id": structure["instalments"][0]["items"][0]["head_id"], "amount_paise": 1}]}]}, 409)
    balanced(school)


def test_a_payment_settles_the_oldest_invoice_first(school, structure):
    student = school.students[0]
    receipt = pay(school, student, 2_500_000)
    assert [(x["title"], x["amount_paise"], x["balance_paise"]) for x in receipt["snapshot"]["lines"]] == [("Term 1", 2_300_000, 0), ("Term 2", 200_000, 1_800_000)]
    account = school.as_("accountant").get(f"/fees/students/{student}")
    assert account["balance_paise"] == account["due_paise"] == 1_800_000 and account["overdue_paise"] == 0
    assert account["ledger"][-1]["balance_paise"] == 1_800_000
    pdf = school.as_("accountant").get(f"/fees/receipts/{receipt['id']}/pdf")
    assert pdf.content.startswith(b"%PDF-")
    school.as_("parent").get(f"/family/{student}/receipts/{receipt['id']}/pdf")
    school.as_("parent_b").get(f"/family/{school.students_b[0]}/receipts/{receipt['id']}/pdf", 404)
    balanced(school)


def test_payment_rules(school, structure):
    student = school.students[2]
    pay(school, student, 99_999_999, 422)
    pay(school, student, 0, 422)
    pay(school, student, 100, 422, mode="cheque")
    pay(school, student, 100, 422, received_on=(TODAY + timedelta(days=1)).isoformat())


def test_the_same_form_sent_twice_makes_one_payment(school, structure):
    student, key = school.students[2], uuid.uuid4().hex
    first = pay(school, student, 50_000, idempotency_key=key)
    second = pay(school, student, 50_000, idempotency_key=key)
    assert first["number"] == second["number"]
    balanced(school)


def test_simultaneous_payments_cannot_overpay(school, structure):
    """Five clerks take the full amount for one student at the same moment. Only one may succeed."""
    student, results = school.students[3], []
    with school.db() as db:
        due = int(db.scalar(select(func.sum(FeeInvoice.total_paise - FeeInvoice.paid_paise)).where(FeeInvoice.student_id == student)))
    ctx = school.ctx("accountant")

    def attempt():
        try:
            with school.db() as db:
                service.collect(db, ctx, student_id=student, amount=due, mode="cash")
            results.append("ok")
        except Exception as exc:
            results.append(getattr(exc, "code", type(exc).__name__))

    threads = [threading.Thread(target=attempt) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["invalid"] * 4 + ["ok"]
    with school.db() as db:
        numbers = list(db.scalars(select(Receipt.number)))
        assert len(numbers) == len(set(numbers))
    balanced(school)


def test_refund_needs_a_second_person_and_reopens_the_invoice(school, structure):
    student, accountant, principal = school.students_b[0], school.as_("accountant"), school.as_("principal")
    receipt = pay(school, student, 2_300_000)
    refund = accountant.post(f"/fees/payments/{receipt['payment_id']}/refund", {"amount_paise": 300_000, "reason": "Activity was cancelled"}, 201)
    accountant.post(f"/fees/payments/{receipt['payment_id']}/refund", {"amount_paise": 2_100_000, "reason": "More than what is left"}, 422)
    accountant.post(f"/fees/refunds/{refund['id']}/decide", {"approve": True}, 403)
    school.as_("teacher").post(f"/fees/refunds/{refund['id']}/decide", {"approve": True}, 403)
    assert principal.post(f"/fees/refunds/{refund['id']}/decide", {"approve": True, "reference": "NEFT123"})["status"] == "approved"
    principal.post(f"/fees/refunds/{refund['id']}/decide", {"approve": True}, 409)
    account = accountant.get(f"/fees/students/{student}")
    assert account["overdue_paise"] == 300_000 and account["payments"][0]["refunded_paise"] == 300_000
    balanced(school)


def test_nobody_approves_their_own_request(school, structure):
    admin = school.as_("school_admin")
    receipt = pay(school, school.students_b[1], 100_000)
    refund = admin.post(f"/fees/payments/{receipt['payment_id']}/refund", {"amount_paise": 100, "reason": "Testing own approval"}, 201)
    admin.post(f"/fees/refunds/{refund['id']}/decide", {"approve": True}, 403)


def test_bounced_cheque(school, structure):
    student, api = school.students_b[1], school.as_("accountant")
    before = api.get(f"/fees/students/{student}")["balance_paise"]
    receipt = pay(school, student, 700_000, mode="cheque", reference="CHQ 1001")
    api.post(f"/fees/payments/{receipt['payment_id']}/bounce", {"reason": "Insufficient funds"})
    api.post(f"/fees/payments/{receipt['payment_id']}/bounce", {"reason": "Insufficient funds"}, 409)
    assert api.get(f"/fees/students/{student}")["balance_paise"] == before
    cash = pay(school, student, 100)
    api.post(f"/fees/payments/{cash['payment_id']}/bounce", {"reason": "Cash can't bounce"}, 409)
    balanced(school)


def test_cancelling_an_invoice(school, structure):
    student, principal = school.students_b[2], school.as_("principal")
    invoice = principal.get(f"/fees/students/{student}")["invoices"][1]
    school.as_("accountant").post(f"/fees/invoices/{invoice['id']}/cancel", {"reason": "Not allowed to"}, 403)
    principal.post(f"/fees/invoices/{invoice['id']}/cancel", {"reason": "Student is leaving"})
    pay(school, student, 100)
    paid = principal.get(f"/fees/students/{student}")["invoices"][0]
    principal.post(f"/fees/invoices/{paid['id']}/cancel", {"reason": "Already part paid"}, 409)
    balanced(school)


def test_concession_reduces_open_invoices_but_not_below_what_was_paid(school, structure):
    student, api, principal = school.students_b[3], school.as_("accountant"), school.as_("principal")
    pay(school, student, 2_200_000)
    kind = api.post("/fees/concession-types", {"name": "Merit 50", "kind": "scholarship", "method": "percent", "percent": 50}, 201)
    api.post("/fees/concession-types", {"name": "Broken", "method": "percent", "percent": 150}, 422)
    asked = api.post("/fees/concessions", {"student_id": str(student), "concession_type_id": kind["id"], "reason": "Topped the class"}, 201)
    api.post(f"/fees/concessions/{asked['id']}/decide", {"approve": True}, 403)
    principal.post(f"/fees/concessions/{asked['id']}/decide", {"approve": True})
    first, second = api.get(f"/fees/students/{student}")["invoices"]
    assert (first["total_paise"], first["status"]) == (2_200_000, "paid")
    assert (second["concession_paise"], second["total_paise"]) == (1_000_000, 1_000_000)
    balanced(school)


def test_concession_arithmetic():
    tuition, activity = uuid.uuid4(), uuid.uuid4()
    lines = [(tuition, 1_000), (activity, 500)]
    half = ConcessionType(name="a", method="percent", percent=50, amount_paise=0, head_ids=[str(tuition)])
    flat = ConcessionType(name="b", method="fixed", percent=0, amount_paise=700, head_ids=[])
    full = ConcessionType(name="c", method="percent", percent=100, amount_paise=0, head_ids=[])
    assert service.concession_on(lines, [half]) == [500, 0]
    assert service.concession_on(lines, [half, flat]) == [1_000, 200]
    assert service.concession_on(lines, [full, flat]) == [1_000, 500]
    assert service.concession_on(lines, []) == [0, 0]


@pytest.mark.parametrize(("rule", "days", "expected"), [
    ({"method": "fixed"}, 5, 0), ({"method": "fixed"}, 8, 10_000), ({"method": "per_day"}, 10, 30_000), ({"method": "per_day"}, 100, 100_000), ({"method": "percent"}, 8, 50_000), ({"method": "fixed", "enabled": False}, 50, 0),
])
def test_late_fee_rules(rule, days, expected):
    base = {"enabled": True, "grace_days": 7, "amount_paise": 10_000, "percent": 5, "cap_paise": 100_000}
    assert service.late_fee_for(base | rule, 1_000_000, days) == expected


def test_nightly_late_fee_is_added_once(school, structure):
    admin = school.as_("school_admin")
    admin.patch("/school/settings", {"late_fee": {"enabled": True, "grace_days": 7, "method": "fixed", "amount_paise": 10_000, "percent": 0, "cap_paise": 0}})
    with school.db() as db:
        first = service.apply_late_fees(db, TODAY)
    with school.db() as db:
        assert first > 0 and service.apply_late_fees(db, TODAY) == 0
    admin.patch("/school/settings", {"late_fee": {"enabled": False}})
    balanced(school)


def test_online_payment_is_verified_and_marked_simulated(client, school, structure):
    parent, child = school.as_("parent"), school.students[0]
    invoice = next(i for i in parent.get(f"/family/{child}/fees")["invoices"] if i["balance_paise"])
    order = parent.post(f"/family/{child}/pay", {"invoice_ids": [invoice["id"]]}, 201)
    provider = LocalProvider()
    body, headers = provider.simulate(order["provider_order_id"], order["amount_paise"], True)
    assert client.post("/api/v1/payments/webhook/local", content=body, headers={"x-local-signature": "0" * 64}).status_code == 400
    assert client.post("/api/v1/payments/webhook/local", content=body.replace(b"paid", b"paid "), headers=headers).status_code == 400
    wrong, signed = provider.simulate(order["provider_order_id"], 1, True)
    assert client.post("/api/v1/payments/webhook/local", content=wrong, headers=signed).status_code == 409
    for _ in range(3):  # providers repeat webhooks
        assert client.post("/api/v1/payments/webhook/local", content=body, headers=headers).status_code == 200
    fees = parent.get(f"/family/{child}/fees")
    online = [p for p in fees["payments"] if p["mode"] == "online"]
    assert len(online) == 1 and online[0]["is_simulated"]
    assert next(i for i in fees["invoices"] if i["id"] == invoice["id"])["status"] == "paid"
    parent.post(f"/family/{child}/pay", {"invoice_ids": [invoice["id"]]}, 409)
    balanced(school)


def test_failed_online_payment_changes_nothing(school, structure):
    parent, child = school.as_("parent2"), school.students[1]
    before = parent.get(f"/family/{child}/fees")
    order = parent.post(f"/family/{child}/pay", {"invoice_ids": [before["invoices"][0]["id"]]}, 201)
    assert parent.post(f"/family/{child}/pay/{order['id']}/simulate", {"succeed": False})["status"] == "failed"
    assert parent.get(f"/family/{child}/fees")["due_paise"] == before["due_paise"]
    parent.post(f"/family/{child}/pay/{order['id']}/simulate", {"succeed": True}, 409)


def test_reports_and_dues(school, structure):
    api = school.as_("accountant")
    summary = api.get("/fees/summary")
    assert summary["billed_paise"] - summary["collected_paise"] == summary["outstanding_paise"]
    report = api.get("/fees/collection")
    assert report["total_paise"] == sum(m["amount_paise"] for m in report["by_mode"]) > 0
    dues = api.get("/fees/dues", page_size=100)
    assert sum(r["due_paise"] for r in dues["items"]) == summary["overdue_paise"]
    assert api.get("/fees/dues/export").content[:2] == b"PK"
    assert api.post("/fees/remind", {"student_ids": [dues["items"][0]["id"]]})["messages"] >= 1


def test_reconciliation(school, structure):
    api = school.as_("accountant")
    pay(school, school.students_b[2], 5_000, mode="upi", reference="UPI-778899")
    sheet = f"Date,Description,Reference,Amount\n{TODAY},School fees,UPI-778899,50.00\n{TODAY},Unknown,XYZ,75.00\n".encode()
    assert api.post("/finance/reconciliation/upload", files={"file": ("bank.csv", sheet)}) == {"added": 2, "skipped": 0, "matched": 1}
    assert api.post("/finance/reconciliation/upload", files={"file": ("bank.csv", sheet)})["skipped"] == 2
    api.post("/finance/reconciliation/upload", status=422, files={"file": ("bank.csv", b"Date,Amount\nyesterday,abc\n")})


def test_expenses(school):
    api, principal = school.as_("accountant"), school.as_("principal")
    category = api.get("/expense-categories")["items"][0]["id"]
    expense = api.post("/expenses", {"spent_on": TODAY.isoformat(), "category_id": category, "payee": "Power company", "amount_paise": 450_000}, 201)
    assert expense["status"] == "pending"
    api.post(f"/expenses/{expense['id']}/decide", {"approve": True}, 403)
    assert principal.post(f"/expenses/{expense['id']}/decide", {"approve": True})["status"] == "approved"
    api.patch(f"/expenses/{expense['id']}", {"amount_paise": 1}, 409)
    api.delete(f"/expenses/{expense['id']}", 409)
    assert api.get("/finance/summary")["expense_paise"] == 450_000


def test_new_student_is_billed_from_the_running_instalment(client, school, structure, heads):
    from app.modules.people import service as people

    with school.db() as db:
        year = db.get_one(AcademicYear, school.year)
        student = people.admit(db, None, {"full_name": "Late Joiner", "gender": "female", "date_of_birth": year.starts_on.replace(year=year.starts_on.year - 15), "admitted_on": TODAY, "section_id": school.section,
                                          "guardians": [{"full_name": "Joiner Parent", "phone": "+91 50000 99999"}]})
        assert service.issue_for_new_student(db, school.ctx("accountant"), student) == 2
    balanced(school)


def test_indian_number_words():
    from app.core.export import in_words, rupees

    assert rupees(12_345_678_90) == "₹1,23,45,678.90" and rupees(99) == "₹0.99" and rupees(-150_000) == "-₹1,500.00"
    assert in_words(120_050) == "one lakh twenty thousand fifty" and in_words(0) == "zero" and in_words(21_000_019) == "two crore ten lakh nineteen"


def test_plan_without_a_school_cannot_see_fees(client):
    empty = School(client, "Empty", students=0)
    assert empty.as_("accountant").get("/fees/summary")["billed_paise"] == 0
    assert empty.as_("accountant").get("/fees/collection")["total_paise"] == 0
