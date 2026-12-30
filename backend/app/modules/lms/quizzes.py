"""Question banks, quizzes and online examinations.

The server fixes the deadline and the question order when an attempt starts, checks the clock on every
save, and marks the answers. The browser is only a display.
"""

import random
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.crud import row_dict
from app.core.errors import AppError, conflict, invalid, not_found
from app.modules.communication.service import notify, notify_families
from app.modules.lms import courses, gradebook
from app.modules.lms.models import Course, Question, Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.modules.people.models import Employee, Enrolment, Student

GRACE = timedelta(seconds=10)  # allows for a slow connection as the clock runs out
CENT = Decimal("0.01")
OBJECTIVE = {"single", "multiple", "true_false", "fill_blank", "matching"}


def _norm(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def check_question(kind: str, options: dict[str, Any], answer: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validates a question and returns it in its stored form."""
    def bad(text: str) -> AppError:
        return invalid(text, options=text)

    if kind in ("single", "multiple"):
        choices = [{"id": str(c.get("id") or i + 1)[:8], "text": str(c.get("text", "")).strip()[:1000]} for i, c in enumerate(options.get("choices", []))]
        ids, correct = [c["id"] for c in choices], [str(c) for c in answer.get("correct", [])]
        if not 2 <= len(choices) <= 10 or any(not c["text"] for c in choices) or len(set(ids)) != len(ids):
            raise bad("Give 2 to 10 choices, each with text.")
        if not correct or not set(correct) <= set(ids) or (kind == "single" and len(correct) != 1):
            raise bad("Mark exactly one correct choice." if kind == "single" else "Mark at least one correct choice.")
        return {"choices": choices}, {"correct": sorted(set(correct))}
    if kind == "true_false":
        if not isinstance(answer.get("value"), bool):
            raise bad("Choose true or false as the answer.")
        return {}, {"value": answer["value"]}
    if kind == "fill_blank":
        accepted = [[str(a).strip()[:200] for a in blank if str(a).strip()] for blank in answer.get("accepted", [])]
        if not 1 <= len(accepted) <= 10 or not all(accepted):
            raise bad("Give at least one accepted answer for every blank.")
        return {"blanks": len(accepted)}, {"accepted": accepted}
    if kind == "matching":
        pairs = [(str(p.get("left", "")).strip()[:300], str(p.get("right", "")).strip()[:300]) for p in options.get("pairs", [])]
        if not 2 <= len(pairs) <= 10 or any(not a or not b for a, b in pairs) or len({b for _, b in pairs}) != len(pairs):
            raise bad("Give 2 to 10 pairs. Every right-hand item must be different.")
        # Right-hand ids are random, so their order gives nothing away.
        right = [{"id": uuid.uuid4().hex[:8], "text": b} for _, b in pairs]
        left = [{"id": f"l{i + 1}", "text": a} for i, (a, _) in enumerate(pairs)]
        return {"left": left, "right": sorted(right, key=lambda r: r["id"])}, {"pairs": {x["id"]: r["id"] for x, r in zip(left, right, strict=True)}}
    if kind == "short":
        return {}, {"accepted": [str(a).strip()[:200] for a in answer.get("accepted", []) if str(a).strip()][:10]}
    return {}, {"model": str(answer.get("model", ""))[:5000]}


def mark(question: Question, response: dict[str, Any], marks: Decimal, negative_percent: int) -> tuple[Decimal | None, bool | None]:
    """Marks for one answer. None means a teacher has to read it.

    Questions with several parts earn part marks. For multiple-select, each wrong choice cancels a right one."""
    kind, answer = question.kind, question.answer
    penalty = -(marks * negative_percent / 100)
    if kind in ("single", "true_false"):
        given = response.get("choice") if kind == "single" else response.get("value")
        if given is None or given == "":
            return Decimal(0), False
        right = (str(given) in answer["correct"]) if kind == "single" else (given is answer["value"])
        return (marks, True) if right else (penalty.quantize(CENT), False)
    if kind == "multiple":
        given, correct = {str(c) for c in response.get("choices") or []}, set(answer["correct"])
        share = Decimal(max(0, len(given & correct) - len(given - correct))) / len(correct)
        return (marks * share).quantize(CENT, ROUND_HALF_UP), given == correct
    if kind == "fill_blank":
        texts = list(response.get("texts") or [])
        hits = sum(_norm(texts[i] if i < len(texts) else "") in {_norm(a) for a in accepted} for i, accepted in enumerate(answer["accepted"]))
        return (marks * hits / len(answer["accepted"])).quantize(CENT, ROUND_HALF_UP), hits == len(answer["accepted"])
    if kind == "matching":
        pairs = response.get("pairs") or {}
        hits = sum(pairs.get(left) == right for left, right in answer["pairs"].items())
        return (marks * hits / len(answer["pairs"])).quantize(CENT, ROUND_HALF_UP), hits == len(answer["pairs"])
    text = _norm(response.get("text"))
    if not text:
        return Decimal(0), False
    if kind == "short" and text in {_norm(a) for a in answer.get("accepted", [])}:
        return marks, True
    return None, None


# Building --------------------------------------------------------------------------------------------------

def need_quiz(db: Session, quiz_id: uuid.UUID, lock: bool = False) -> Quiz:
    query = select(Quiz).where(Quiz.id == quiz_id, Quiz.deleted_at.is_(None))
    quiz = db.scalars(query.with_for_update() if lock else query).first()
    if quiz is None:
        raise not_found("Quiz")
    return quiz


def need_own(db: Session, ctx: Ctx, quiz_id: uuid.UUID, lock: bool = False) -> Quiz:
    quiz = need_quiz(db, quiz_id, lock)
    courses.need_own(db, ctx, quiz.course_id)
    return quiz


def check_quiz(values: dict[str, Any]) -> None:
    if values.get("opens_at") and values.get("closes_at") and values["closes_at"] <= values["opens_at"]:
        raise invalid("The quiz must close after it opens.", closes_at="Must be later.")
    if values.get("kind") == "online_exam" and not (values.get("minutes") and values.get("closes_at")):
        raise invalid("An online examination needs a time limit and a closing time.", minutes="This is required.")
    if values.get("results") == "after_close" and not values.get("closes_at"):
        raise invalid("Set a closing time, or show results another way.", closes_at="This is required.")


def has_attempts(db: Session, quiz_id: uuid.UUID) -> bool:
    return db.scalar(select(QuizAttempt.id).where(QuizAttempt.quiz_id == quiz_id).limit(1)) is not None


def set_questions(db: Session, quiz: Quiz, rows: list[dict[str, Any]]) -> None:
    if has_attempts(db, quiz.id):
        raise conflict("Students have started this quiz, so its questions are fixed.")
    found = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_([r["question_id"] for r in rows]), Question.deleted_at.is_(None)))}
    if len(found) != len(rows):
        raise invalid("A question was removed from the bank. Reload the page.", questions="Not found.")
    for old in db.scalars(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id)):
        db.delete(old)
    db.flush()
    db.add_all(QuizQuestion(quiz_id=quiz.id, question_id=r["question_id"], marks=r.get("marks") or found[r["question_id"]].marks, position=i) for i, r in enumerate(rows))
    db.flush()


def publish(db: Session, ctx: Ctx, quiz: Quiz) -> Quiz:
    if quiz.status != "draft":
        raise conflict("This quiz is already published.")
    rows = list(db.scalars(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id)))
    if not rows:
        raise conflict("Add questions before publishing.")
    if quiz.draw_count:
        if quiz.draw_count > len(rows):
            raise invalid(f"The quiz has only {len(rows)} questions to draw from.", draw_count="Too many.")
        if len({r.marks for r in rows}) > 1:
            raise invalid("When questions are drawn at random, they must all carry the same marks.", draw_count="Give every question the same marks.")
    quiz.status = "published"
    course = db.get_one(Course, quiz.course_id)
    gradebook.item_for(db, course.id, "quiz", quiz.id, quiz.title, quiz_max(quiz, rows))
    notify_families(db, courses.student_ids(db, course), "exam_schedule" if quiz.kind == "online_exam" else "homework", f"{course.title}: {quiz.title}",
                    f"Opens {quiz.opens_at:%d %b}." if quiz.opens_at else "Open now.", f"/learn/quizzes/{quiz.id}", include_students=True)
    audit(db, ctx, "lms.quiz_publish", "quizzes", quiz.id, summary=f"Published {quiz.title}")
    db.flush()
    return quiz


def quiz_max(quiz: Quiz, rows: list[QuizQuestion]) -> Decimal:
    return rows[0].marks * quiz.draw_count if quiz.draw_count and rows else sum((r.marks for r in rows), Decimal(0))


# Attempts --------------------------------------------------------------------------------------------------

def availability(db: Session, quiz: Quiz, student_id: uuid.UUID) -> dict[str, Any]:
    now = datetime.now(UTC)
    attempts = list(db.scalars(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.student_id == student_id).order_by(QuizAttempt.number)))
    running = next((a for a in attempts if a.status == "in_progress" and (a.deadline_at is None or a.deadline_at > now)), None)
    reason = None
    if quiz.status != "published":
        reason = "This quiz is closed."
    elif quiz.opens_at and now < quiz.opens_at:
        reason = "This quiz has not opened yet."
    elif quiz.closes_at and now >= quiz.closes_at:
        reason = "This quiz has closed."
    elif running is None and len(attempts) >= quiz.attempts_allowed:
        reason = "You have used all your attempts."
    return {"attempts": attempts, "running": running, "can_start": running is None and reason is None, "reason": reason if running is None else None, "left": max(0, quiz.attempts_allowed - len(attempts))}


def start(db: Session, student_id: uuid.UUID, quiz_id: uuid.UUID) -> QuizAttempt:
    quiz = need_quiz(db, quiz_id)
    courses.need_student_course(db, student_id, quiz.course_id)
    db.scalars(select(Student).where(Student.id == student_id).with_for_update()).one()  # two tabs can't both start
    for stale in db.scalars(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz_id, QuizAttempt.student_id == student_id, QuizAttempt.status == "in_progress", QuizAttempt.deadline_at < datetime.now(UTC))):
        finish(db, stale, auto=True)
    state = availability(db, quiz, student_id)
    if state["running"]:
        return state["running"]  # type: ignore[no-any-return]
    if not state["can_start"]:
        raise conflict(state["reason"])
    rows = list(db.scalars(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id).order_by(QuizQuestion.position)))
    questions = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_([r.question_id for r in rows])))}
    dice = random.SystemRandom()
    if quiz.draw_count:
        rows = dice.sample(rows, quiz.draw_count)
    if quiz.shuffle_questions:
        dice.shuffle(rows)
    layout = []
    for row in rows:
        entry: dict[str, Any] = {"question_id": str(row.question_id), "marks": str(row.marks)}
        choices = [c["id"] for c in questions[row.question_id].options.get("choices", [])]
        if quiz.shuffle_options and choices:
            dice.shuffle(choices)
            entry["order"] = choices
        layout.append(entry)
    now = datetime.now(UTC)
    ends = [t for t in (now + timedelta(minutes=quiz.minutes) if quiz.minutes else None, quiz.closes_at) if t]
    attempt = QuizAttempt(quiz_id=quiz.id, student_id=student_id, number=len(state["attempts"]) + 1, started_at=now, deadline_at=min(ends) if ends else None, layout=layout,
                          max_marks=sum((r.marks for r in rows), Decimal(0)))
    db.add(attempt)
    db.flush()
    return attempt


def need_attempt(db: Session, attempt_id: uuid.UUID, student_id: uuid.UUID | None = None, lock: bool = False) -> QuizAttempt:
    query = select(QuizAttempt).where(QuizAttempt.id == attempt_id)
    attempt = db.scalars(query.with_for_update() if lock else query).first()
    if attempt is None or (student_id and attempt.student_id != student_id):
        raise not_found("Attempt")
    return attempt


def paper(db: Session, attempt: QuizAttempt) -> dict[str, Any]:
    """What the student sees during an attempt. Answers and explanations are never included."""
    quiz = db.get_one(Quiz, attempt.quiz_id)
    questions = {str(q.id): q for q in db.scalars(select(Question).where(Question.id.in_([uuid.UUID(e["question_id"]) for e in attempt.layout])))}
    answers = {str(a.question_id): a.response for a in db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id))}
    items = []
    for entry in attempt.layout:
        question = questions[entry["question_id"]]
        options = dict(question.options)
        if "order" in entry:
            by_id = {c["id"]: c for c in options["choices"]}
            options["choices"] = [by_id[i] for i in entry["order"] if i in by_id]
        items.append({"id": question.id, "kind": question.kind, "prompt": question.prompt, "options": options, "marks": float(entry["marks"]), "response": answers.get(entry["question_id"], {})})
    now = datetime.now(UTC)
    return {"attempt_id": attempt.id, "quiz_id": quiz.id, "title": quiz.title, "instructions": quiz.instructions, "number": attempt.number, "started_at": attempt.started_at, "deadline_at": attempt.deadline_at,
            "server_time": now, "seconds_left": max(0, int((attempt.deadline_at - now).total_seconds())) if attempt.deadline_at else None, "negative_percent": quiz.negative_percent,
            "max_marks": float(attempt.max_marks), "questions": items}


def clean_response(question: Question, response: dict[str, Any]) -> dict[str, Any]:
    """Keeps only the expected keys and sizes, so nothing odd is stored."""
    kind = question.kind
    if kind == "single":
        choice = str(response.get("choice") or "")
        return {"choice": choice} if choice in {c["id"] for c in question.options["choices"]} else {}
    if kind == "multiple":
        valid = {c["id"] for c in question.options["choices"]}
        return {"choices": sorted({str(c) for c in response.get("choices") or [] if str(c) in valid})}
    if kind == "true_false":
        return {"value": response["value"]} if isinstance(response.get("value"), bool) else {}
    if kind == "fill_blank":
        return {"texts": [str(t)[:200] for t in list(response.get("texts") or [])[: question.options["blanks"]]]}
    if kind == "matching":
        lefts, rights = {x["id"] for x in question.options["left"]}, {x["id"] for x in question.options["right"]}
        return {"pairs": {a: b for a, b in (response.get("pairs") or {}).items() if a in lefts and b in rights}}
    return {"text": str(response.get("text") or "")[: 500 if kind == "short" else 20_000]}


def save_answer(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID, question_id: uuid.UUID, response: dict[str, Any]) -> dict[str, Any]:
    attempt = need_attempt(db, attempt_id, student_id, lock=True)
    now = datetime.now(UTC)
    if attempt.status != "in_progress":
        raise conflict("This attempt has already been submitted.", "attempt_closed")
    if attempt.deadline_at and now > attempt.deadline_at + GRACE:
        raise conflict("Time is up. Your saved answers have been submitted.", "time_up")
    if str(question_id) not in {e["question_id"] for e in attempt.layout}:
        raise not_found("Question")
    answer = db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt_id, QuizAnswer.question_id == question_id)).first() or QuizAnswer(attempt_id=attempt_id, question_id=question_id)
    answer.response, answer.saved_at = clean_response(db.get_one(Question, question_id), response), now
    db.add(answer)
    db.flush()
    return {"saved_at": now, "seconds_left": max(0, int((attempt.deadline_at - now).total_seconds())) if attempt.deadline_at else None}


def finish(db: Session, attempt: QuizAttempt, auto: bool = False) -> QuizAttempt:
    """Submit and mark. Questions a teacher must read leave the attempt waiting for grading."""
    if attempt.status != "in_progress":
        raise conflict("This attempt has already been submitted.", "attempt_closed")
    quiz = db.get_one(Quiz, attempt.quiz_id)
    worth = {uuid.UUID(e["question_id"]): Decimal(e["marks"]) for e in attempt.layout}
    questions = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(worth)))}
    answers = {a.question_id: a for a in db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id))}
    now = datetime.now(UTC)
    for question_id, marks in worth.items():
        answer = answers.get(question_id) or QuizAnswer(attempt_id=attempt.id, question_id=question_id, response={}, saved_at=now)
        answer.marks, answer.is_correct = mark(questions[question_id], answer.response, marks, quiz.negative_percent)
        db.add(answer)
    attempt.submitted_at, attempt.auto_submitted = (attempt.deadline_at if auto and attempt.deadline_at else now), auto
    attempt.status = "submitted"
    db.flush()
    _score(db, attempt, quiz)
    return attempt


def _score(db: Session, attempt: QuizAttempt, quiz: Quiz) -> None:
    answers = list(db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id)))
    if any(a.marks is None for a in answers):
        return
    # Negative marks can cancel other marks, but a paper never scores below zero.
    attempt.score = max(Decimal(0), sum((a.marks for a in answers if a.marks is not None), Decimal(0)))
    attempt.status = "graded"
    db.flush()
    final = final_score(db, quiz, attempt.student_id)
    if final is not None:
        rows = list(db.scalars(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id)))
        gradebook.set_grade(db, gradebook.item_for(db, quiz.course_id, "quiz", quiz.id, quiz.title, quiz_max(quiz, rows)), attempt.student_id, final)


def final_score(db: Session, quiz: Quiz, student_id: uuid.UUID) -> Decimal | None:
    scores = [s for s in db.scalars(select(QuizAttempt.score).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.student_id == student_id, QuizAttempt.status == "graded").order_by(QuizAttempt.number)) if s is not None]
    if not scores:
        return None
    if quiz.scoring == "average":
        return (sum(scores, Decimal(0)) / len(scores)).quantize(CENT, ROUND_HALF_UP)
    return {"highest": max(scores), "first": scores[0], "last": scores[-1]}[quiz.scoring]


def close_expired(db: Session) -> int:
    """Every minute: submit attempts whose time ran out while the student was away."""
    rows = list(db.scalars(select(QuizAttempt).where(QuizAttempt.status == "in_progress", QuizAttempt.deadline_at < datetime.now(UTC) - GRACE).limit(500).with_for_update(skip_locked=True)))
    for attempt in rows:
        finish(db, attempt, auto=True)
    return len(rows)


def results_visible(quiz: Quiz) -> bool:
    if quiz.results == "immediately":
        return True
    if quiz.results == "after_close":
        return bool(quiz.closes_at and datetime.now(UTC) >= quiz.closes_at)
    return quiz.results_released


def result(db: Session, attempt: QuizAttempt, staff: bool = False) -> dict[str, Any]:
    quiz = db.get_one(Quiz, attempt.quiz_id)
    summary = {"attempt_id": attempt.id, "quiz_id": quiz.id, "title": quiz.title, "number": attempt.number, "status": attempt.status, "submitted_at": attempt.submitted_at, "auto_submitted": attempt.auto_submitted,
               "max_marks": float(attempt.max_marks), "pass_percent": quiz.pass_percent, "visible": staff or results_visible(quiz)}
    if not summary["visible"]:
        return summary
    questions = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_([uuid.UUID(e["question_id"]) for e in attempt.layout])))}
    answers = {a.question_id: a for a in db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id))}
    # While other students can still take the quiz, a student sees marks but not the correct answers.
    reveal = staff or quiz.closes_at is None or datetime.now(UTC) >= quiz.closes_at
    items = []
    for entry in attempt.layout:
        question_id = uuid.UUID(entry["question_id"])
        question, answer = questions[question_id], answers.get(question_id)
        items.append({"id": question.id, "kind": question.kind, "prompt": question.prompt, "options": question.options, "worth": float(entry["marks"]), "response": answer.response if answer else {},
                      "marks": float(answer.marks) if answer and answer.marks is not None else None, "is_correct": answer.is_correct if answer else False, "feedback": answer.feedback if answer else "",
                      "answer": question.answer if reveal else None, "explanation": question.explanation if reveal else ""})
    return summary | {"score": float(attempt.score) if attempt.score is not None else None, "percent": round(float(attempt.score) * 100 / float(attempt.max_marks), 1) if attempt.score is not None and attempt.max_marks else None, "questions": items, "answers_shown": reveal}


def grade_answers(db: Session, ctx: Ctx, attempt_id: uuid.UUID, rows: list[dict[str, Any]]) -> dict[str, Any]:
    attempt = need_attempt(db, attempt_id, lock=True)
    quiz = need_own(db, ctx, attempt.quiz_id)
    if attempt.status == "in_progress":
        raise conflict("The student is still working on this attempt.")
    worth = {e["question_id"]: Decimal(e["marks"]) for e in attempt.layout}
    answers = {str(a.question_id): a for a in db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt_id))}
    changes = {}
    for row in rows:
        key = str(row["question_id"])
        if key not in answers:
            raise not_found("Question")
        if not 0 <= row["marks"] <= worth[key]:
            raise invalid(f"Marks must be from 0 to {worth[key]:g}.", marks="Outside the allowed range.")
        before = answers[key].marks
        answers[key].marks, answers[key].feedback, answers[key].is_correct = row["marks"], row.get("feedback") or "", row["marks"] == worth[key]
        changes[key] = [float(before) if before is not None else None, float(row["marks"])]
    db.flush()
    _score(db, attempt, quiz)
    audit(db, ctx, "lms.quiz_grade", "quiz_attempts", attempt.id, summary=f"Graded an attempt at {quiz.title}", changes=changes)
    if attempt.status == "graded" and results_visible(quiz):
        student = db.get_one(Student, attempt.student_id)
        notify(db, [student.user_id], "assignment_graded", f"Your result for {quiz.title} is ready", "", f"/learn/quizzes/{quiz.id}", student_id=student.id)
    return result(db, attempt, staff=True)


def overview(db: Session, ctx: Ctx, quiz: Quiz) -> dict[str, Any]:
    """Results for the teacher, with how each question performed."""
    course = db.get_one(Course, quiz.course_id)
    attempts: dict[uuid.UUID, list[QuizAttempt]] = defaultdict(list)
    for attempt in db.scalars(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id).order_by(QuizAttempt.number)):
        attempts[attempt.student_id].append(attempt)
    people = db.execute(select(Student.id, Student.full_name, Enrolment.roll_no).join(Enrolment, Enrolment.student_id == Student.id).where(
        Student.id.in_(courses.student_ids(db, course) | set(attempts)), Enrolment.academic_year_id == course.academic_year_id).order_by(Enrolment.section_id, Enrolment.roll_no))
    rows = [{"id": p.id, "name": p.full_name, "roll_no": p.roll_no, "final": float(f) if (f := final_score(db, quiz, p.id)) is not None else None,
             "attempts": [row_dict(a, ("tenant_id", "layout")) for a in attempts.get(p.id, [])]} for p in people]
    stats: dict[uuid.UUID, list[QuizAnswer]] = defaultdict(list)
    for answer in db.scalars(select(QuizAnswer).join(QuizAttempt, QuizAttempt.id == QuizAnswer.attempt_id).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.status != "in_progress")):
        stats[answer.question_id].append(answer)
    questions = []
    for link, question in db.execute(select(QuizQuestion, Question).join(Question, Question.id == QuizQuestion.question_id).where(QuizQuestion.quiz_id == quiz.id).order_by(QuizQuestion.position)):
        given = [a for a in stats[question.id] if a.marks is not None]
        questions.append({"id": question.id, "prompt": question.prompt, "kind": question.kind, "marks": float(link.marks), "difficulty": question.difficulty, "answered": len(stats[question.id]),
                          "average_percent": round(float(sum(max(a.marks, Decimal(0)) for a in given) / len(given) / link.marks * 100)) if given and link.marks else None})  # type: ignore[type-var]
    finals = [r["final"] for r in rows if r["final"] is not None]
    maximum = float(quiz_max(quiz, list(db.scalars(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id)))))
    teacher = db.scalar(select(Employee.full_name).where(Employee.id == course.teacher_id)) if course.teacher_id else None
    return {"quiz": row_dict(quiz) | {"max_marks": maximum, "course": course.title, "teacher": teacher}, "students": rows, "questions": questions, "average": round(sum(finals) / len(finals), 1) if finals else None,
            "passed": sum(f * 100 >= quiz.pass_percent * maximum for f in finals), "taken": len(finals), "waiting": sum(a.status == "submitted" for r in attempts.values() for a in r)}


def random_pick(db: Session, bank_id: uuid.UUID, count: int, difficulty: str | None, exclude: set[uuid.UUID]) -> list[uuid.UUID]:
    query = select(Question.id).where(Question.bank_id == bank_id, Question.deleted_at.is_(None))
    ids = [i for i in db.scalars(query.where(Question.difficulty == difficulty) if difficulty else query) if i not in exclude]
    if len(ids) < count:
        raise invalid(f"The bank has only {len(ids)} matching questions.", count="Not enough questions.")
    return random.SystemRandom().sample(ids, count)


def bank_counts(db: Session) -> dict[uuid.UUID, int]:
    return dict(db.execute(select(Question.bank_id, func.count()).where(Question.deleted_at.is_(None)).group_by(Question.bank_id)).tuples().all())
