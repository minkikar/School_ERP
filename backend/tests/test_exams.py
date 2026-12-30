"""Board rules, marks entry, results and report cards."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.modules.academics import rules as engine
from app.modules.academics.boards import BOARDS
from tests.world import TODAY


def cbse(key="secondary"):
    group = next(g for g in BOARDS[0]["groups"] if g["key"] == key)
    return engine.Rules.model_validate(group["rules"])


# The rules engine ----------------------------------------------------------------------------------------------

def test_every_board_profile_is_valid_and_states_its_evidence():
    assert len(BOARDS) >= 30
    for board in BOARDS:
        for group in board["groups"]:
            engine.Rules.model_validate(group["rules"])
            assert group["evidence"] in ("official", "secondary", "starter") and group["source"]


@pytest.mark.parametrize(("percent", "grade"), [("100", "A1"), ("91", "A1"), ("90.5", "A1"), ("90.4", "A2"), ("81", "A2"), ("50.5", "C1"), ("33", "D"), ("32.5", "D"), ("32.4", "E"), ("0", "E")])
def test_grade_bands_match_the_official_class_xi_table(percent, grade):
    assert engine.grade_for(cbse("senior"), Decimal(percent)) == grade


def test_a_separate_pass_mark_for_theory():
    rules = cbse("senior")
    parts = rules.components
    assert engine.score_subject(rules, parts, {"TH": 26, "IA": 20}, "scored")["passed"] is False  # 32.5% in theory
    assert engine.score_subject(rules, parts, {"TH": 27, "IA": 20}, "scored")["passed"] is True
    assert engine.score_subject(rules, parts, {"TH": 27}, "scored")["passed"] is None
    assert engine.score_subject(rules, parts, {}, "absent")["grade"] == "AB"
    assert engine.score_subject(rules, parts, {}, "exempt")["counts"] is False


def outcome(rules, passes, aggregate=60, compulsory=False):
    return engine.decide(rules, [{"counts": True, "passed": p} for p in passes], Decimal(aggregate), compulsory_failed=compulsory)


def test_pass_compartment_and_fail():
    secondary, senior = cbse(), cbse("senior")
    assert outcome(secondary, [True] * 5) == "pass"
    assert outcome(secondary, [True] * 3 + [False] * 2) == "compartment"
    assert outcome(secondary, [True] * 2 + [False] * 3) == "fail"
    assert outcome(secondary, [True] * 4 + [None]) == "incomplete"
    # Five passes are enough, so a sixth subject can fail...
    assert outcome(senior, [True] * 5 + [False]) == "pass"
    # ...unless it is a subject that must be passed.
    assert outcome(senior, [True] * 5 + [False], compulsory=True) == "compartment"


def test_changed_rules_change_results_without_code():
    rules = cbse().model_copy(update={"passing": engine.PassRule(subject_percent=Decimal(35), aggregate_percent=Decimal(40))})
    assert engine.score_subject(rules, rules.components, {"TH": 30, "PT": 1, "MA": 1, "PF": 1, "SE": 1}, "scored")["passed"] is False
    assert outcome(rules, [True] * 5, aggregate=39) == "fail"


@pytest.mark.parametrize("change", [{"bands": [{"grade": "A", "from_percent": 50}]}, {"bands": [{"grade": "A", "from_percent": 0}, {"grade": "B", "from_percent": 0}]}, {"components": []}, {"surprise": 1},
                                    {"components": [{"code": "TH", "name": "A", "max": 50}, {"code": "TH", "name": "B", "max": 50}]}])
def test_broken_rules_are_refused(school, change):
    admin = school.as_("school_admin")
    policy = admin.get("/academics/policies")[0]
    admin.put(f"/academics/policies/{policy['id']}", {"name": policy["name"], "rules": policy["rules"] | change}, 422)


# An examination from start to finish ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def exam(school):
    api = school.as_("exam_coordinator")
    made = api.post("/exams", {"name": "Half-yearly", "kind": "term", "weight": 40}, 201)
    assert api.post(f"/exams/{made['id']}/classes", {"class_ids": [str(school.classes[10])]})["papers"] == 6
    return made


def test_schedule_and_clashes(school, exam):
    api = school.as_("exam_coordinator")
    api.post(f"/exams/{exam['id']}/status", {"status": "scheduled"}, 409)
    papers = api.get(f"/exams/{exam['id']}")["papers"]
    for n, paper in enumerate(papers):
        api.patch(f"/exam-papers/{paper['id']}", {"date": (TODAY - timedelta(days=20 - n)).isoformat(), "starts_at": "09:00", "minutes": 180})
    clash = api.patch(f"/exam-papers/{papers[1]['id']}", {"date": (TODAY - timedelta(days=20)).isoformat(), "starts_at": "11:00", "minutes": 60}, 409)
    assert clash["error"]["code"] == "class_clash"
    api.patch(f"/exam-papers/{papers[1]['id']}", {"date": (TODAY - timedelta(days=19)).isoformat(), "starts_at": "09:00", "minutes": 180})
    assert api.post(f"/exams/{exam['id']}/status", {"status": "scheduled"})["status"] == "scheduled"
    assert len(school.as_("parent").get(f"/family/{school.students[0]}/exams")[0]["papers"]) == 6
    api.post(f"/exams/{exam['id']}/status", {"status": "marks_entry"})


SCORES = {0: (72, 5, 5, 5, 5), 1: (40, 3, 3, 3, 3), 2: (20, 2, 2, 2, 2), 3: (60, 4, 4, 4, 4)}
CODES = ("TH", "PT", "MA", "PF", "SE")


def row(student, n, **change):
    return {"student_id": str(student), "marks": dict(zip(CODES, SCORES[n], strict=True)) | change}


def test_marks_entry_rules(school, exam):
    teacher, other = school.as_("teacher"), school.as_("teacher2")
    mine = teacher.get("/mark-sheets")
    assert len(mine) == 6 and {s["section"] for s in mine} == {"Class 10 A"}
    sheet = mine[0]["id"]
    other.get(f"/mark-sheets/{sheet}", 403)
    other.put(f"/mark-sheets/{sheet}", {"rows": []}, 403)
    teacher.put(f"/mark-sheets/{sheet}", {"rows": [row(school.students[0], 0, TH=81)]}, 422)
    teacher.put(f"/mark-sheets/{sheet}", {"rows": [row(school.students[0], 0, TH=-1)]}, 422)
    teacher.put(f"/mark-sheets/{sheet}", {"rows": [row(school.students[0], 0, TH="abc")]}, 422)
    teacher.put(f"/mark-sheets/{sheet}", {"rows": [row(school.students[0], 0, TH="NaN")]}, 422)
    teacher.put(f"/mark-sheets/{sheet}", {"rows": [row(school.students_b[0], 0)]}, 422)
    saved = teacher.put(f"/mark-sheets/{sheet}", {"rows": [row(school.students[0], 0, TH="72.5")]})
    assert saved["status"] == "in_progress" and next(s for s in saved["students"] if s["id"] == str(school.students[0]))["total"] == 92.5
    assert teacher.put(f"/mark-sheets/{sheet}", {"rows": [], "submit": True}, 409)["error"]["code"] == "marks_missing"


def test_verification_needs_a_second_person(school, exam):
    coordinator = school.as_("exam_coordinator")
    for who, students in (("teacher", school.students), ("teacher2", school.students_b)):
        api = school.as_(who)
        for sheet in api.get("/mark-sheets"):
            rows = [row(s, n) for n, s in enumerate(students)]
            if sheet["subject"] == "Hindi" and who == "teacher":
                rows[3] = {"student_id": str(students[3]), "state": "absent"}
            api.put(f"/mark-sheets/{sheet['id']}", {"rows": rows, "submit": True})
            api.put(f"/mark-sheets/{sheet['id']}", {"rows": rows}, 409)
            api.post(f"/mark-sheets/{sheet['id']}/review", {"approve": True}, 403)
    coordinator.post(f"/exams/{exam['id']}/status", {"status": "review"}, 409)
    sheets = coordinator.get("/mark-sheets", exam_id=exam["id"])
    coordinator.post(f"/mark-sheets/{sheets[0]['id']}/review", {"approve": False}, 422)
    coordinator.post(f"/mark-sheets/{sheets[0]['id']}/review", {"approve": False, "remarks": "Check roll 2"})
    fixer = school.as_("teacher" if sheets[0]["section"].endswith("A") else "teacher2")
    fixer.put(f"/mark-sheets/{sheets[0]['id']}", {"rows": [], "submit": True})
    for sheet in sheets:
        coordinator.post(f"/mark-sheets/{sheet['id']}/review", {"approve": True})


def test_nobody_verifies_marks_they_entered(school):
    admin = school.as_("school_admin")
    made = admin.post("/exams", {"name": "Quick test", "kind": "unit_test", "weight": 0}, 201)
    admin.post(f"/exams/{made['id']}/classes", {"class_ids": [str(school.classes[10])], "single_max": 20})
    paper = admin.get(f"/exams/{made['id']}")["papers"][0]
    assert paper["max_marks"] == 20
    for p in admin.get(f"/exams/{made['id']}")["papers"][1:]:
        admin.delete(f"/exam-papers/{p['id']}")
    admin.patch(f"/exam-papers/{paper['id']}", {"date": TODAY.isoformat()})
    admin.post(f"/exams/{made['id']}/status", {"status": "scheduled"})
    admin.post(f"/exams/{made['id']}/status", {"status": "marks_entry"})
    sheet = admin.get("/mark-sheets", exam_id=made["id"])[0]
    people = school.students if sheet["section"].endswith("A") else school.students_b
    admin.put(f"/mark-sheets/{sheet['id']}", {"rows": [{"student_id": str(s), "marks": {"TH": 10}} for s in people], "submit": True})
    admin.post(f"/mark-sheets/{sheet['id']}/review", {"approve": True}, 403)


def test_results_stay_private_until_published(school, exam):
    coordinator, principal, parent, child = school.as_("exam_coordinator"), school.as_("principal"), school.as_("parent"), school.students[0]
    coordinator.post(f"/exams/{exam['id']}/status", {"status": "review"})
    assert parent.get(f"/family/{child}/results")["exams"] == []
    school.as_("teacher").get(f"/exams/{exam['id']}/results", 409)
    coordinator.post(f"/exams/{exam['id']}/status", {"status": "approved"}, 403)
    principal.post(f"/exams/{exam['id']}/status", {"status": "approved"})
    coordinator.post(f"/exams/{exam['id']}/status", {"status": "published"}, 403)
    principal.post(f"/exams/{exam['id']}/status", {"status": "published"})
    principal.post(f"/exams/{exam['id']}/status", {"status": "review"}, 409)
    result = parent.get(f"/family/{child}/results")["exams"][0]
    assert (result["percent"], result["grade"], result["outcome"], result["section_rank"]) == (92.0, "A1", "pass", None)


def test_result_calculation(school, exam):
    rows = {r["student_id"]: r for r in school.as_("principal").get(f"/exams/{exam['id']}/results", section_id=str(school.section))}
    second, third, fourth = (rows[str(school.students[n])] for n in (1, 2, 3))
    assert (second["percent"], second["outcome"]) == (52.0, "pass")
    assert (third["percent"], third["outcome"], third["grade"]) == (28.0, "fail", "E")
    hindi = next(s for s in fourth["subjects"] if s["subject"] == "Hindi")
    assert hindi["grade"] == "AB" and fourth["outcome"] == "compartment"
    assert fourth["percent"] == round(76 * 5 / 6, 2)


def test_analytics_and_export(school, exam):
    data = school.as_("principal").get(f"/exams/{exam['id']}/analytics")
    assert data["students"] == 8 and data["incomplete"] == 0 and len(data["subjects"]) == 6 and len(data["sections"]) == 2
    assert school.as_("exam_coordinator").get(f"/exams/{exam['id']}/results/export").content[:2] == b"PK"


def test_ranks_appear_only_when_the_school_turns_them_on(school, exam):
    from app.modules.exams.service import compute, need_exam

    admin = school.as_("school_admin")
    policy = next(p for p in admin.get("/academics/policies") if "Class 10" in p["classes"])
    admin.put(f"/academics/policies/{policy['id']}", {"name": policy["name"], "rules": policy["rules"] | {"show_rank": True}})
    with school.db() as db:
        compute(db, need_exam(db, __import__("uuid").UUID(exam["id"])))
    ranks = {r["student_id"]: r["section_rank"] for r in admin.get(f"/exams/{exam['id']}/results", section_id=str(school.section))}
    assert [ranks[str(s)] for s in school.students] == [1, 3, 4, 2]


def test_recheck(school, exam):
    parent, coordinator, child = school.as_("parent"), school.as_("exam_coordinator"), school.students[0]
    subject = parent.get(f"/family/{child}/results")["exams"][0]["subjects"][0]
    school.as_("student").post(f"/family/{child}/recheck", {"paper_id": subject["paper_id"], "reason": "Please check question four"}, 403)
    asked = parent.post(f"/family/{child}/recheck", {"paper_id": subject["paper_id"], "reason": "Please check question four"}, 201)
    parent.post(f"/family/{child}/recheck", {"paper_id": subject["paper_id"], "reason": "Please check it again"}, 409)
    coordinator.post(f"/exam-rechecks/{asked['id']}/finish", {"accept": True, "marks": {"TH": 80}, "response": "Incomplete marks"}, 422)
    coordinator.post(f"/exam-rechecks/{asked['id']}/finish", {"accept": True, "marks": dict(zip(CODES, (78, 5, 5, 5, 5), strict=True)), "response": "Question four was missed"})
    after = parent.get(f"/family/{child}/results")["exams"][0]
    assert after["percent"] == 93.0 and after["subjects"][0]["recheck"] == "completed"
    assert any(e["action"] == "exams.revaluation" for e in school.as_("school_admin").get("/audit", action="exams.")["items"])


def test_report_cards(school, exam):
    coordinator, principal, teacher, parent, child = (school.as_(w) for w in ("exam_coordinator", "principal", "teacher", "parent")), None, None, None, school.students[0]
    coordinator, principal, teacher, parent = (school.as_(w) for w in ("exam_coordinator", "principal", "teacher", "parent"))
    areas = teacher.get(f"/co-scholastic/{school.section}")
    teacher.put("/co-scholastic", {"section_id": str(school.section), "rows": [{"student_id": str(child), "area": areas["areas"][0], "grade": "A"}]})
    teacher.put("/co-scholastic", {"section_id": str(school.section), "rows": [{"student_id": str(child), "area": "Juggling", "grade": "A"}]}, 422)
    assert coordinator.post(f"/report-cards/{school.section}/prepare")["prepared"] == 4
    card = next(c for c in teacher.get("/report-cards", section_id=str(school.section)) if c["student_id"] == str(child))
    teacher.patch(f"/report-cards/{card['id']}/remark", {"remark": "A thoughtful, steady learner."})
    assert parent.get(f"/family/{child}/results")["report_cards"] == []
    parent.get(f"/family/{child}/report-cards/{card['id']}/pdf", 404)
    coordinator.post(f"/report-cards/{school.section}/publish", status=403)
    assert principal.post(f"/report-cards/{school.section}/publish")["published"] == 4
    teacher.patch(f"/report-cards/{card['id']}/remark", {"remark": "Changed later"}, 409)
    published = parent.get(f"/family/{child}/results")["report_cards"][0]
    assert published["percent"] == 93.0 and published["data"]["co_scholastic"] == {areas["areas"][0]: "A"}
    assert parent.get(f"/family/{child}/report-cards/{card['id']}/pdf").content.startswith(b"%PDF-")
    school.as_("parent_b").get(f"/family/{school.students_b[0]}/report-cards/{card['id']}/pdf", 404)


def test_question_papers_stay_with_the_coordinator(school, exam):
    coordinator = school.as_("exam_coordinator")
    paper = coordinator.get(f"/exams/{exam['id']}")["papers"][0]
    file = coordinator.post("/files", status=201, files={"file": ("paper.pdf", b"%PDF-1.4 secret")}, data={"kind": "exam"})
    coordinator.post("/attachments", {"entity": "exam_papers", "entity_id": paper["id"], "file_id": file["id"]}, 201)
    for who in ("teacher", "student", "parent", "librarian"):
        school.as_(who).get(f"/files/{file['id']}/link", 404)
        assert school.as_(who).get(f"/attachments/exam_papers/{paper['id']}", None).status_code == 403
