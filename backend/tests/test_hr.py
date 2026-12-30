"""Leave, staff attendance and payroll."""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as Row

import pytest

from app.modules.hr.service import pay_lines
from tests.world import TODAY, School


@pytest.fixture(scope="module")
def place(client):
    school = School(client, "People School")
    school.as_("school_admin").patch("/school/settings", {"working_weekdays": [0, 1, 2, 3, 4, 5, 6]})
    return school


def component(name, kind="earning", method="fixed", basic=False, prorated=True, position=0):
    return Row(name=name, kind=kind, method=method, is_basic=basic, is_prorated=prorated, position=position)


SALARY = [(Row(amount_paise=3_000_000, percent=Decimal(0)), component("Basic", basic=True)), (Row(amount_paise=0, percent=Decimal(20)), component("HRA", method="percent_of_basic")),
          (Row(amount_paise=0, percent=Decimal(12)), component("PF", "deduction", "percent_of_basic")), (Row(amount_paise=20_000, percent=Decimal(0)), component("PT", "deduction", prorated=False))]


@pytest.mark.parametrize(("unpaid", "expected"), [(0, [3_000_000, 600_000, 20_000, 360_000]), (3, [2_700_000, 540_000, 20_000, 324_000]), (30, [0, 0, 20_000, 0])])
def test_salary_arithmetic(unpaid, expected):
    lines = pay_lines(SALARY, 30, Decimal(unpaid))
    assert [x["amount_paise"] for x in lines] == expected
    assert all(x["amount_paise"] % 100 == 0 for x in lines)


def test_leave(place):
    teacher, hr, principal = place.as_("teacher"), place.as_("hr_manager"), place.as_("principal")
    types = {t["code"]: t["id"] for t in hr.get("/leave-types")["items"]}
    body = {"leave_type_id": types["CL"], "from_date": TODAY.isoformat(), "to_date": (TODAY + timedelta(days=1)).isoformat(), "reason": "Family function"}
    asked = teacher.post("/leave", body, 201)
    assert asked["days"] == 2
    teacher.post("/leave", body, 409)
    teacher.post("/leave", body | {"from_date": (TODAY + timedelta(days=10)).isoformat(), "to_date": (TODAY + timedelta(days=30)).isoformat()}, 422)
    teacher.post("/leave", body | {"employee_id": str(place.employees["teacher2"])}, 403)
    teacher.post(f"/leave/requests/{asked['id']}/decide", {"approve": True}, 403)
    principal.post(f"/leave/requests/{asked['id']}/decide", {"approve": True})
    balance = next(b for b in teacher.get("/leave/mine")["balances"] if b["code"] == "CL")
    assert (balance["used"], balance["left"]) == (2, 10)
    today = next(s for s in hr.get("/staff-attendance")["staff"] if s["id"] == str(place.employees["teacher"]))
    assert today["status"] == "leave" and today["source"] == "leave"
    own = principal.post("/leave", body | {"leave_type_id": types["SL"]}, 201)
    principal.post(f"/leave/requests/{own['id']}/decide", {"approve": True}, 403)


def test_payroll_from_attendance_to_payslip(place):
    hr, principal, teacher = place.as_("hr_manager"), place.as_("principal"), place.as_("teacher2")
    month = (TODAY.replace(day=1) - timedelta(days=1)).replace(day=1)
    parts = {c["code"]: c["id"] for c in hr.get("/salary-components")["items"]}
    lines = [{"component_id": parts["BASIC"], "amount_paise": 3_100_000}, {"component_id": parts["PF"], "percent": 12}]
    person = str(place.employees["teacher2"])
    hr.post(f"/salaries/{person}", {"effective_from": month.isoformat(), "lines": lines[1:]}, 422)
    hr.post(f"/salaries/{person}", {"effective_from": month.isoformat(), "lines": lines}, 201)
    days = 31 if month.month in (1, 3, 5, 7, 8, 10, 12) else (30 if month.month != 2 else 28)
    for n, status in ((3, "absent"), (4, "half_day"), (5, "late")):
        hr.post("/staff-attendance", {"date": month.replace(day=n).isoformat(), "rows": [{"employee_id": person, "status": status}]})
    run = hr.post("/payroll", {"month": month.isoformat()}, 201)
    slip = hr.get(f"/payroll/{run['id']}/payslips")[0]
    basic = round(3_100_000 * (days - 1.5) / days / 100) * 100
    assert slip["unpaid_days"] == 1.5 and abs(slip["gross_paise"] - basic) <= 100 and slip["net_paise"] == slip["gross_paise"] - slip["deduction_paise"]
    again = hr.post("/payroll", {"month": month.isoformat()}, 201)
    assert again["id"] == run["id"] and again["net_paise"] == run["net_paise"]
    slip = hr.get(f"/payroll/{run['id']}/payslips")[0]  # recalculating a draft replaces its payslips
    assert teacher.get("/payslips/mine") == []
    teacher.get(f"/payslips/{slip['id']}/pdf", 404)
    hr.post(f"/payroll/{run['id']}/action", {"action": "approve"}, 403)
    hr.post(f"/payroll/{run['id']}/action", {"action": "pay"}, 409)
    principal.post(f"/payroll/{run['id']}/action", {"action": "approve"})
    hr.post("/payroll", {"month": month.isoformat()}, 409)
    hr.post("/staff-attendance", {"date": month.replace(day=6).isoformat(), "rows": [{"employee_id": person, "status": "absent"}]}, 409)
    hr.post(f"/salaries/{person}", {"effective_from": month.isoformat(), "lines": lines}, 409)
    hr.post(f"/payroll/{run['id']}/action", {"action": "pay"})
    assert teacher.get("/payslips/mine")[0]["net_paise"] == slip["net_paise"]
    assert teacher.get(f"/payslips/{slip['id']}/pdf").content.startswith(b"%PDF-")
    place.as_("teacher").get(f"/payslips/{slip['id']}/pdf", 404)
    assert hr.get(f"/payroll/{run['id']}/export").content[:2] == b"PK"


def test_no_payroll_for_the_future(place):
    place.as_("hr_manager").post("/payroll", {"month": date(TODAY.year + 1, 6, 1).isoformat()}, 422)


def test_leaving_staff_lose_access(place):
    admin, librarian = place.as_("school_admin"), place.as_("librarian")
    librarian.get("/library/summary")
    admin.patch(f"/employees/{place.employees['librarian']}", {"status": "left", "left_on": TODAY.isoformat()})
    librarian.get("/library/summary", 403)
