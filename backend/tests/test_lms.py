"""Courses, assignments, online examinations and the gradebook."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.modules.lms import gradebook, quizzes
from app.modules.lms.models import Question, QuizAttempt


def when(**delta):
    return (datetime.now(UTC) + timedelta(**delta)).isoformat()


@pytest.fixture(scope="module")
def course(school):
    teacher = school.as_("teacher")
    made = teacher.post("/courses", {"title": "Science 10A", "subject_id": str(school.subjects["SCI"]), "class_id": str(school.classes[10]), "section_ids": [str(school.section)]}, 201)
    teacher.post(f"/courses/{made['id']}/status", {"status": "published"}, 409)
    unit = teacher.post(f"/courses/{made['id']}/units", {"title": "Light"}, 201)
    first = teacher.post(f"/courses/{made['id']}/lessons", {"unit_id": unit["id"], "title": "Reflection", "body": "Light bounces."}, 201)
    second = teacher.post(f"/courses/{made['id']}/lessons", {"unit_id": unit["id"], "title": "Refraction", "body": "Light bends.", "prerequisite_id": first["id"]}, 201)
    teacher.post(f"/courses/{made['id']}/status", {"status": "published"})
    return made | {"unit": unit["id"], "lessons": [first["id"], second["id"]]}


# Courses and lessons -------------------------------------------------------------------------------------------

def test_teachers_build_courses_only_for_their_own_sections(school, course):
    school.as_("teacher").post("/courses", {"title": "Not mine", "class_id": str(school.classes[10]), "section_ids": [str(school.section_b)]}, 403)
    other = school.as_("teacher2")
    other.get(f"/courses/{course['id']}", 403)
    other.post(f"/courses/{course['id']}/units", {"title": "Intruder"}, 403)
    assert course["id"] not in {c["id"] for c in other.get("/courses")}


def test_students_see_only_their_own_courses(school, course):
    assert [c["title"] for c in school.as_("student").get("/learn/courses")] == ["Science 10A"]
    assert school.as_("student_b").get("/learn/courses") == []
    school.as_("student_b").get(f"/learn/courses/{course['id']}", 404)
    school.as_("student_b").get(f"/learn/lessons/{course['lessons'][0]}", 404)


def test_prerequisites_and_progress(school, course):
    student, (first, second) = school.as_("student"), course["lessons"]
    states = [x["state"] for u in student.get(f"/learn/courses/{course['id']}")["units"] for x in u["lessons"]]
    assert states == ["open", "locked"]
    outline = str(student.get(f"/learn/courses/{course['id']}"))
    assert "Light bends" not in outline
    student.get(f"/learn/lessons/{second}", 403)
    student.post(f"/learn/lessons/{second}/complete", status=403)
    assert student.post(f"/learn/lessons/{first}/complete")["percent"] == 50
    assert student.get(f"/learn/lessons/{second}")["body"] == "Light bends."
    assert student.post(f"/learn/lessons/{second}/complete")["percent"] == 100
    school.as_("teacher").delete(f"/lessons/{first}", 409)


def test_prerequisites_cannot_loop(school, course):
    teacher, (first, second) = school.as_("teacher"), course["lessons"]
    teacher.put(f"/lessons/{first}", {"unit_id": course["unit"], "title": "Reflection", "body": "Light bounces.", "prerequisite_id": second}, 422)
    teacher.put(f"/lessons/{first}", {"unit_id": course["unit"], "title": "Reflection", "kind": "link", "url": "javascript:alert(1)"}, 422)


# Assignments ---------------------------------------------------------------------------------------------------

def test_assignment_from_draft_to_grade(school, course):
    teacher, student = school.as_("teacher"), school.as_("student")
    body = {"course_id": course["id"], "title": "Ray diagrams", "instructions": "Draw three.", "max_marks": 10, "due_at": when(days=2)}
    work = teacher.post("/assignments", body, 201)
    assert student.get("/learn/assignments") == []
    student.post(f"/learn/assignments/{work['id']}/submit", {"body": "Early"}, 404)
    teacher.post(f"/assignments/{work['id']}/publish")
    assert student.get("/learn/assignments")[0]["state"] == "to_do"
    student.post(f"/learn/assignments/{work['id']}/submit", {"body": "  "}, 422)
    student.post(f"/learn/assignments/{work['id']}/submit", {"body": "My draft", "final": False})
    assert teacher.get(f"/assignments/{work['id']}/submissions")["students"][0]["attempts"] == []
    file = student.post("/files", status=201, files={"file": ("work.pdf", b"%PDF-1.4 work")}, data={"kind": "submission"})
    first = student.post(f"/learn/assignments/{work['id']}/submit", {"body": "Done", "file_ids": [file["id"]]})
    assert first["attempt"] == 1 and first["marks"] is None
    teacher.get(f"/files/{file['id']}/link")
    school.as_("teacher2").get(f"/files/{file['id']}/link", 404)
    school.as_("student2").get(f"/files/{file['id']}/link", 404)
    school.as_("teacher2").post(f"/submissions/{first['id']}/grade", {"marks": 5}, 403)
    teacher.post(f"/submissions/{first['id']}/grade", {"marks": 11}, 422)
    teacher.post(f"/submissions/{first['id']}/grade", {"return_for_changes": True}, 422)
    teacher.post(f"/submissions/{first['id']}/grade", {"return_for_changes": True, "feedback": "Label the angles"})
    mine = student.get("/learn/assignments")[0]
    assert mine["state"] == "returned" and mine["submission"]["feedback"] == "Label the angles"
    second = student.post(f"/learn/assignments/{work['id']}/submit", {"body": "Labelled"})
    assert second["attempt"] == 2
    teacher.post(f"/submissions/{first['id']}/grade", {"marks": 5}, 409)
    assert teacher.post(f"/submissions/{second['id']}/grade", {"marks": 8.5, "feedback": "Better"})["marks"] == 8.5
    student.post(f"/learn/assignments/{work['id']}/submit", {"body": "Again"}, 409)
    parent = school.as_("parent").get(f"/family/{school.students[0]}/assignments")[0]
    assert parent["submission"]["marks"] == 8.5 and parent["can_submit"] is False


def test_late_work(school, course):
    teacher, student = school.as_("teacher"), school.as_("student2")
    strict = teacher.post("/assignments", {"course_id": course["id"], "title": "Strict", "due_at": when(days=1), "allow_late": False}, 201)
    lenient = teacher.post("/assignments", {"course_id": course["id"], "title": "Lenient", "due_at": when(days=1), "late_penalty_percent": 20}, 201)
    for work in (strict, lenient):
        teacher.post(f"/assignments/{work['id']}/publish")
        with school.db() as db:
            from app.modules.lms.models import Assignment

            db.get_one(Assignment, uuid.UUID(work["id"])).due_at = datetime.now(UTC) - timedelta(hours=1)
    student.post(f"/learn/assignments/{strict['id']}/submit", {"body": "Sorry"}, 409)
    late = student.post(f"/learn/assignments/{lenient['id']}/submit", {"body": "Sorry"})
    assert late["is_late"]
    graded = teacher.post(f"/submissions/{late['id']}/grade", {"marks": 10})
    assert (graded["marks"], graded["penalty"]) == (8.0, 2.0)


def test_homework_without_a_course(school):
    teacher = school.as_("teacher")
    teacher.post("/assignments", {"kind": "homework", "title": "Read", "section_ids": [str(school.section_b)], "subject_id": str(school.subjects["ENG"])}, 403)
    work = teacher.post("/assignments", {"kind": "homework", "title": "Read chapter 2", "section_ids": [str(school.section)], "subject_id": str(school.subjects["ENG"])}, 201)
    teacher.post(f"/assignments/{work['id']}/publish")
    assert "Read chapter 2" in {a["title"] for a in school.as_("student").get("/learn/assignments")}
    assert school.as_("student_b").get("/learn/assignments") == []


# Marking ------------------------------------------------------------------------------------------------------

def question(kind, options, answer):
    stored = quizzes.check_question(kind, options, answer)
    return Question(kind=kind, prompt="?", options=stored[0], answer=stored[1])


FOUR = {"choices": [{"id": c, "text": c.upper()} for c in "abcd"]}


@pytest.mark.parametrize(("kind", "options", "answer", "response", "expected"), [
    ("single", FOUR, {"correct": ["b"]}, {"choice": "b"}, (4, True)),
    ("single", FOUR, {"correct": ["b"]}, {"choice": "a"}, (-1, False)),
    ("single", FOUR, {"correct": ["b"]}, {}, (0, False)),
    ("true_false", {}, {"value": False}, {"value": False}, (4, True)),
    ("true_false", {}, {"value": False}, {"value": True}, (-1, False)),
    ("multiple", FOUR, {"correct": ["a", "b"]}, {"choices": ["a", "b"]}, (4, True)),
    ("multiple", FOUR, {"correct": ["a", "b"]}, {"choices": ["a"]}, (2, False)),
    ("multiple", FOUR, {"correct": ["a", "b"]}, {"choices": ["a", "c"]}, (0, False)),
    ("multiple", FOUR, {"correct": ["a", "b"]}, {"choices": ["a", "b", "c", "d"]}, (0, False)),
    ("fill_blank", {}, {"accepted": [["Delhi", "New Delhi"], ["1947"]]}, {"texts": ["  new   DELHI ", "1950"]}, (2, False)),
    ("short", {}, {"accepted": ["photosynthesis"]}, {"text": "Photosynthesis "}, (4, True)),
    ("short", {}, {"accepted": ["photosynthesis"]}, {"text": "plants eat light"}, (None, None)),
    ("short", {}, {}, {"text": ""}, (0, False)),
    ("long", {}, {}, {"text": "An essay"}, (None, None)),
])
def test_marking(kind, options, answer, response, expected):
    marks, right = quizzes.mark(question(kind, options, answer), response, Decimal(4), 25)
    assert (None if marks is None else float(marks), right) == expected


def test_matching_gives_part_marks_and_hides_the_pairs():
    q = question("matching", {"pairs": [{"left": "H2O", "right": "Water"}, {"left": "NaCl", "right": "Salt"}]}, {})
    assert "pairs" not in q.options and [x["id"] for x in q.options["left"]] == ["l1", "l2"]
    half = {"l1": q.answer["pairs"]["l1"], "l2": q.answer["pairs"]["l1"]}
    assert quizzes.mark(q, {"pairs": half}, Decimal(4), 0) == (Decimal(2), False)


@pytest.mark.parametrize(("kind", "options", "answer"), [("single", FOUR, {"correct": ["a", "b"]}), ("single", {"choices": FOUR["choices"][:1]}, {"correct": ["a"]}), ("multiple", FOUR, {"correct": []}), ("multiple", FOUR, {"correct": ["z"]}),
                                                         ("true_false", {}, {}), ("fill_blank", {}, {"accepted": [[]]}), ("matching", {"pairs": [{"left": "a", "right": "x"}, {"left": "b", "right": "x"}]}, {})])
def test_broken_questions_are_refused(kind, options, answer):
    with pytest.raises(Exception, match="."):
        quizzes.check_question(kind, options, answer)


# An online examination -----------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def paper(school, course):
    teacher = school.as_("teacher")
    bank = teacher.post("/question-banks", {"name": "Light", "subject_id": str(school.subjects["SCI"])}, 201)
    add = lambda **body: teacher.post(f"/question-banks/{bank['id']}/questions", body, 201)["id"]  # noqa: E731
    ids = [add(kind="single", prompt="Which is a mirror?", options=FOUR, answer={"correct": ["b"]}, marks=4, explanation="SECRET-EXPLANATION"), add(kind="true_false", prompt="Light bends in water.", answer={"value": True}, marks=2),
           add(kind="long", prompt="Explain total internal reflection.", answer={"model": "SECRET-MODEL"}, marks=4)]
    quiz = teacher.post(f"/courses/{course['id']}/quizzes", {"title": "Light test", "kind": "online_exam", "minutes": 30, "closes_at": when(hours=2), "negative_percent": 25, "attempts_allowed": 1, "shuffle_questions": True, "shuffle_options": True}, 201)
    teacher.post(f"/courses/{course['id']}/quizzes", {"title": "No limit", "kind": "online_exam"}, 422)
    teacher.post(f"/quizzes/{quiz['id']}/publish", status=409)
    teacher.put(f"/quizzes/{quiz['id']}/questions", {"questions": [{"question_id": q} for q in ids]}, 204)
    school.as_("student").get(f"/learn/quizzes/{quiz['id']}", 404)
    teacher.post(f"/quizzes/{quiz['id']}/publish")
    return {"quiz": quiz["id"], "questions": ids, "bank": bank["id"]}


def test_answers_never_reach_the_browser_during_an_attempt(school, paper):
    student = school.as_("student")
    school.as_("student_b").post(f"/learn/quizzes/{paper['quiz']}/start", status=404)
    started = student.post(f"/learn/quizzes/{paper['quiz']}/start")
    text = str(started)
    assert "SECRET" not in text and "correct" not in text and "'answer'" not in text
    assert started["seconds_left"] <= 1800 and len(started["questions"]) == 3
    again = student.post(f"/learn/quizzes/{paper['quiz']}/start")
    assert again["attempt_id"] == started["attempt_id"] and [q["id"] for q in again["questions"]] == [q["id"] for q in started["questions"]]


def test_saving_submitting_and_grading(school, course, paper):
    student, teacher = school.as_("student"), school.as_("teacher")
    attempt = student.post(f"/learn/quizzes/{paper['quiz']}/start")["attempt_id"]
    single, boolean, essay = paper["questions"]
    save = lambda q, r, status=200: student.put(f"/learn/attempts/{attempt}/answers/{q}", {"response": r}, status)  # noqa: E731
    save(single, {"choice": "a"})
    save(boolean, {"value": True, "extra": "x" * 9000})
    save(essay, {"text": "Because of the critical angle."})
    save(str(uuid.uuid4()), {"choice": "a"}, 404)
    school.as_("student2").put(f"/learn/attempts/{attempt}/answers/{single}", {"response": {"choice": "b"}}, 404)
    resumed = student.get(f"/learn/attempts/{attempt}")
    assert resumed["open"] and next(q for q in resumed["paper"]["questions"] if q["id"] == single)["response"] == {"choice": "a"}
    done = student.post(f"/learn/attempts/{attempt}/submit")
    assert done["status"] == "submitted" and done["score"] is None and "SECRET" not in str(done)
    save(single, {"choice": "b"}, 409)
    student.post(f"/learn/attempts/{attempt}/submit", status=409)
    student.post(f"/learn/quizzes/{paper['quiz']}/start", status=409)
    teacher.put(f"/questions/{single}", {"kind": "single", "prompt": "Changed?", "options": FOUR, "answer": {"correct": ["a"]}}, 409)
    teacher.post(f"/quiz-attempts/{attempt}/grade", {"rows": [{"question_id": essay, "marks": 5}]}, 422)
    school.as_("teacher2").post(f"/quiz-attempts/{attempt}/grade", {"rows": [{"question_id": essay, "marks": 3}]}, 403)
    graded = teacher.post(f"/quiz-attempts/{attempt}/grade", {"rows": [{"question_id": essay, "marks": 3, "feedback": "Good"}]})
    assert graded["status"] == "graded" and graded["score"] == 4.0  # -1 + 2 + 3
    overview = teacher.get(f"/quizzes/{paper['quiz']}/results")
    assert overview["taken"] == 1 and next(s for s in overview["students"] if s["id"] == str(school.students[0]))["final"] == 4.0
    book = teacher.get(f"/courses/{course['id']}/gradebook")
    item = next(i for i in book["items"] if i["source"] == "quiz")
    assert next(s for s in book["students"] if s["id"] == str(school.students[0]))["grades"][item["id"]]["marks"] == 4.0


def test_the_server_clock_decides(school, paper):
    """Time runs out on the server whatever the browser says, and saved answers still count."""
    student = school.as_("student2")
    attempt = student.post(f"/learn/quizzes/{paper['quiz']}/start")["attempt_id"]
    student.put(f"/learn/attempts/{attempt}/answers/{paper['questions'][0]}", {"response": {"choice": "b"}})
    with school.db() as db:
        db.get_one(QuizAttempt, uuid.UUID(attempt)).deadline_at = datetime.now(UTC) - timedelta(minutes=1)
    late = student.put(f"/learn/attempts/{attempt}/answers/{paper['questions'][1]}", {"response": {"value": True}}, 409)
    assert late["error"]["code"] == "time_up"
    with school.db() as db:
        assert quizzes.close_expired(db) == 1
        assert quizzes.close_expired(db) == 0
    result = student.get(f"/learn/attempts/{attempt}")
    assert result["open"] is False and result["result"]["auto_submitted"] and result["result"]["score"] == 4.0


def test_drawn_questions_attempt_limits_and_scoring(school, course, paper):
    teacher, student = school.as_("teacher"), school.as_("student")
    for n in range(6):
        teacher.post(f"/question-banks/{paper['bank']}/questions", {"kind": "true_false", "prompt": f"Fact {n} is true.", "answer": {"value": True}, "difficulty": "easy"}, 201)
    quiz = teacher.post(f"/courses/{course['id']}/quizzes", {"title": "Practice", "attempts_allowed": 2, "scoring": "average", "draw_count": 4, "results": "when_released"}, 201)
    picked = teacher.post(f"/quizzes/{quiz['id']}/pick", {"bank_id": paper["bank"], "count": 6, "difficulty": "easy"})["question_ids"]
    teacher.post(f"/quizzes/{quiz['id']}/pick", {"bank_id": paper["bank"], "count": 50}, 422)
    teacher.put(f"/quizzes/{quiz['id']}/questions", {"questions": [{"question_id": q, "marks": 1} for q in picked]}, 204)
    teacher.post(f"/quizzes/{quiz['id']}/publish")
    for answer in (True, False):
        started = student.post(f"/learn/quizzes/{quiz['id']}/start")
        assert len(started["questions"]) == 4 and started["deadline_at"] is None
        for q in started["questions"]:
            student.put(f"/learn/attempts/{started['attempt_id']}/answers/{q['id']}", {"response": {"value": answer}})
        hidden = student.post(f"/learn/attempts/{started['attempt_id']}/submit")
        assert hidden["visible"] is False and "score" not in hidden
    student.post(f"/learn/quizzes/{quiz['id']}/start", status=409)
    concealed = next(i for c in student.get("/learn/grades") for i in c["items"] if i["title"] == "Practice")
    assert concealed["hidden"] and concealed["grade"] is None
    teacher.post(f"/quizzes/{quiz['id']}/release")
    assert student.get(f"/learn/quizzes/{quiz['id']}")["final"] == 2.0


# Gradebook, analytics and discussion ----------------------------------------------------------------------------

def scores(*rows):
    return [(Decimal(a), Decimal(b), False) for a, b in rows]


def test_dropping_the_lowest_helps_the_student_most():
    # 8/80 is the lowest percentage, but the big paper is what hurts the total.
    assert gradebook.category_percent(scores((8, 10), (10, 100), (1, 10)), 1) == Decimal(45)
    assert gradebook.category_percent(scores((5, 10)), 1) == Decimal(50)
    assert gradebook.category_percent([], 1) is None
    assert gradebook.category_percent([*scores((9, 10)), (Decimal(0), Decimal(10), True)], 1) == Decimal(0)


def test_weights_and_excused_work(school, course):
    teacher, student = school.as_("teacher"), str(school.students[2])
    book = teacher.get(f"/courses/{course['id']}/gradebook")
    names = {c["name"]: c for c in book["categories"]}
    teacher.put(f"/courses/{course['id']}/gradebook/categories", {"categories": [{"id": c["id"], "name": c["name"], "weight": 10} for c in book["categories"]]}, 422)
    items = [teacher.post(f"/courses/{course['id']}/gradebook/items", {"category_id": names[c]["id"], "title": t, "max_marks": 50}, 201)["id"] for c, t in (("Assignments", "Project"), ("Tests", "Viva"), ("Tests", "Missed viva"))]
    teacher.put(f"/gradebook-items/{items[0]}/grade", {"student_id": student, "marks": 40})
    teacher.put(f"/gradebook-items/{items[1]}/grade", {"student_id": student, "marks": 25})
    teacher.put(f"/gradebook-items/{items[2]}/grade", {"student_id": student, "marks": 0, "is_excused": True})
    teacher.put(f"/gradebook-items/{items[1]}/grade", {"student_id": student, "marks": 51}, 422)
    teacher.put(f"/gradebook-items/{items[1]}/grade", {"student_id": str(school.students_b[0]), "marks": 5}, 404)
    row = next(s for s in teacher.get(f"/courses/{course['id']}/gradebook")["students"] if s["id"] == student)
    assert row["total"] == round((80 * 40 + 50 * 30) / 70, 1) and row["letter"] == "B2"


def test_analytics_flags_students_with_reasons(school, course):
    data = school.as_("teacher").get(f"/courses/{course['id']}/analytics")
    flagged = [s for s in data["students"] if s["needs_support"]]
    assert flagged and all(s["reasons"] for s in flagged)


def test_discussions(school, course):
    student, teacher = school.as_("student"), school.as_("teacher")
    school.as_("student_b").post(f"/courses/{course['id']}/discussions", {"title": "Hello there", "body": "Hi"}, 404)
    doubt = student.post(f"/courses/{course['id']}/discussions", {"kind": "doubt", "title": "Why is the sky blue?", "body": "Please explain"}, 201)
    teacher.post(f"/discussions/{doubt['id']}/posts", {"body": "Scattering of light."}, 201)
    thread = student.get(f"/discussions/{doubt['id']}")
    assert thread["status"] == "answered" and thread["posts"][0]["is_answer"]
    student.patch(f"/discussions/{doubt['id']}", {"is_hidden": True}, 403)
    teacher.patch(f"/discussions/{doubt['id']}", {"is_hidden": True})
    student.get(f"/discussions/{doubt['id']}", 404)
    assert any("replied" in n["title"] for n in student.get("/notifications")["items"])
