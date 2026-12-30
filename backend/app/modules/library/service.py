import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Ctx
from app.core.errors import conflict, invalid, not_found
from app.modules.communication.service import notify
from app.modules.library.models import Book, BookCopy, Loan, Reservation
from app.modules.people.models import Employee, Student

HOLD_DAYS = 3


def policy(db: Session) -> dict[str, Any]:
    from app.modules.tenancy.router import school_settings

    return school_settings(db)["library"]  # type: ignore[no-any-return]


def fine_for(rule: dict[str, Any], due_on: date, on: date) -> int:
    return max(0, (on - due_on).days) * int(rule["fine_per_day_paise"])


def _borrower(db: Session, student_id: uuid.UUID | None, employee_id: uuid.UUID | None) -> tuple[Any, bool]:
    if (student_id is None) == (employee_id is None):
        raise invalid("Choose a student or a staff member.", student_id="Choose one borrower.")
    person: Any = db.get(Student, student_id) if student_id else db.get(Employee, employee_id)
    if person is None or person.deleted_at or person.status not in ("active", "on_leave"):
        raise invalid("This person can't borrow books.", student_id="Not an active borrower.")
    return person, student_id is not None


def issue(db: Session, ctx: Ctx, accession_no: str, student_id: uuid.UUID | None, employee_id: uuid.UUID | None) -> Loan:
    person, is_student = _borrower(db, student_id, employee_id)
    copy = db.scalars(select(BookCopy).where(func.lower(BookCopy.accession_no) == accession_no.strip().lower()).with_for_update()).first()
    if copy is None:
        raise not_found("Book copy")
    rule, who = policy(db), (Loan.student_id == student_id if is_student else Loan.employee_id == employee_id)
    held = db.scalar(select(func.count(Loan.id)).where(who, Loan.returned_on.is_(None))) or 0
    limit = rule["student_limit" if is_student else "staff_limit"]
    if held >= limit:
        raise conflict(f"{person.full_name} already has {held} books, the most allowed.", "limit_reached")
    if db.scalar(select(func.count(Loan.id)).where(who, Loan.returned_on.is_(None), Loan.due_on < date.today())):
        raise conflict(f"{person.full_name} has an overdue book. Return it first.")
    if copy.status == "reserved":
        hold = db.scalars(select(Reservation).where(Reservation.copy_id == copy.id, Reservation.status == "ready")).first()
        if hold and (hold.student_id, hold.employee_id) != (student_id, employee_id):
            raise conflict("This copy is being held for someone else.")
        if hold:
            hold.status = "fulfilled"
    elif copy.status != "available":
        raise conflict(f"This copy is {copy.status}.")
    today = date.today()
    loan = Loan(copy_id=copy.id, student_id=student_id, employee_id=employee_id, issued_on=today, due_on=today + timedelta(days=rule["student_days" if is_student else "staff_days"]), issued_by=ctx.user_id)
    copy.status = "issued"
    db.add(loan)
    db.flush()
    book = db.get_one(Book, copy.book_id)
    audit(db, ctx, "library.issue", "library_loans", loan.id, summary=f"Issued “{book.title}” to {person.full_name}")
    notify(db, [person.user_id], "library", f"Borrowed: {book.title}", f"Return by {loan.due_on:%d %b %Y}.", "/learn/library" if is_student else "")
    return loan


def give_back(db: Session, ctx: Ctx, loan_id: uuid.UUID, condition: str, note: str, fine_paid: bool) -> Loan:
    loan = db.scalars(select(Loan).where(Loan.id == loan_id).with_for_update()).first()
    if loan is None or loan.returned_on:
        raise conflict("This book has already been returned.")
    copy = db.scalars(select(BookCopy).where(BookCopy.id == loan.copy_id).with_for_update()).one()
    loan.returned_on, loan.condition_note = date.today(), note
    loan.fine_paise = fine_for(policy(db), loan.due_on, date.today()) + (copy.price_paise if condition == "lost" else 0)
    loan.fine_paid = fine_paid or loan.fine_paise == 0
    copy.status = {"good": "available", "damaged": "damaged", "lost": "lost"}[condition]
    book = db.get_one(Book, copy.book_id)
    if copy.status == "available":
        _offer(db, copy, book)
    db.flush()
    audit(db, ctx, "library.return", "library_loans", loan.id, summary=f"Returned “{book.title}”" + (f", {condition}" if condition != "good" else ""), changes={"fine_paise": [0, loan.fine_paise]} if loan.fine_paise else {})
    return loan


def _offer(db: Session, copy: BookCopy, book: Book) -> None:
    """Hold a returned copy for the first person waiting."""
    waiting = db.scalars(select(Reservation).where(Reservation.book_id == book.id, Reservation.status == "waiting").order_by(Reservation.created_at).with_for_update()).first()
    if waiting is None:
        return
    copy.status = "reserved"
    waiting.status, waiting.copy_id, waiting.ready_until, waiting.notified_at = "ready", copy.id, date.today() + timedelta(days=HOLD_DAYS), datetime.now(UTC)
    person: Any = db.get(Student, waiting.student_id) if waiting.student_id else db.get(Employee, waiting.employee_id)
    notify(db, [person.user_id], "library", f"Ready to collect: {book.title}", f"Held for you until {waiting.ready_until:%d %b}.", "/learn/library")


def renew(db: Session, ctx: Ctx, loan_id: uuid.UUID) -> Loan:
    loan = db.scalars(select(Loan).where(Loan.id == loan_id).with_for_update()).first()
    if loan is None or loan.returned_on:
        raise not_found("Loan")
    rule = policy(db)
    if loan.renewals >= rule["renewals"]:
        raise conflict(f"This loan has already been renewed {loan.renewals} times.")
    if loan.due_on < date.today():
        raise conflict("An overdue book can't be renewed.")
    book_id = db.scalar(select(BookCopy.book_id).where(BookCopy.id == loan.copy_id))
    if db.scalar(select(Reservation.id).where(Reservation.book_id == book_id, Reservation.status == "waiting").limit(1)):
        raise conflict("Someone is waiting for this book, so it can't be renewed.")
    loan.due_on, loan.renewals = date.today() + timedelta(days=rule["student_days" if loan.student_id else "staff_days"]), loan.renewals + 1
    db.flush()
    audit(db, ctx, "library.renew", "library_loans", loan.id, summary=f"Renewed until {loan.due_on:%d %b %Y}")
    return loan


def reserve(db: Session, ctx: Ctx, book_id: uuid.UUID, student_id: uuid.UUID | None, employee_id: uuid.UUID | None) -> Reservation:
    _borrower(db, student_id, employee_id)
    if db.get(Book, book_id) is None:
        raise not_found("Book")
    if db.scalar(select(func.count(BookCopy.id)).where(BookCopy.book_id == book_id, BookCopy.status == "available")):
        raise conflict("A copy is on the shelf now, so there is no need to reserve it.")
    who = Reservation.student_id == student_id if student_id else Reservation.employee_id == employee_id
    if db.scalar(select(Reservation.id).where(Reservation.book_id == book_id, who, Reservation.status.in_(("waiting", "ready")))):
        raise conflict("This book is already reserved for this person.")
    row = Reservation(book_id=book_id, student_id=student_id, employee_id=employee_id)
    db.add(row)
    db.flush()
    audit(db, ctx, "library.reserve", "library_reservations", row.id, summary="Reserved a book")
    return row


def loans(db: Session, *where: Any, limit: int = 200) -> list[dict[str, Any]]:
    from app.core.crud import row_dict

    rule, today = policy(db), date.today()
    rows = db.execute(select(Loan, BookCopy.accession_no, Book.title, Book.author, Student.full_name, Employee.full_name.label("staff")).join(BookCopy, BookCopy.id == Loan.copy_id).join(Book, Book.id == BookCopy.book_id)
                      .outerjoin(Student, Student.id == Loan.student_id).outerjoin(Employee, Employee.id == Loan.employee_id).where(*where).order_by(Loan.returned_on.desc().nulls_first(), Loan.due_on).limit(limit))
    return [row_dict(loan) | {"accession_no": no, "title": title, "author": author, "borrower": student or staff, "is_overdue": loan.returned_on is None and loan.due_on < today,
                              "fine_due_paise": loan.fine_paise if loan.returned_on else fine_for(rule, loan.due_on, today)} for loan, no, title, author, student, staff in rows]


def remind_loans(db: Session, today: date) -> int:
    """Two days before the due date, and weekly while overdue. Also lets go of holds nobody collected."""
    for hold in db.scalars(select(Reservation).where(Reservation.status == "ready", Reservation.ready_until < today)):
        hold.status = "cancelled"
        if copy := db.get(BookCopy, hold.copy_id):
            copy.status = "available"
            _offer(db, copy, db.get_one(Book, copy.book_id))
    count = 0
    for loan, title, user_id in db.execute(select(Loan, Book.title, func.coalesce(Student.user_id, Employee.user_id)).join(BookCopy, BookCopy.id == Loan.copy_id).join(Book, Book.id == BookCopy.book_id)
                                           .outerjoin(Student, Student.id == Loan.student_id).outerjoin(Employee, Employee.id == Loan.employee_id).where(Loan.returned_on.is_(None), Loan.due_on <= today + timedelta(days=2))):
        late = (today - loan.due_on).days
        if late == -2 or (late > 0 and late % 7 == 1):
            count += notify(db, [user_id], "library", f"{'Overdue' if late > 0 else 'Due soon'}: {title}", f"{'Was due' if late > 0 else 'Return by'} {loan.due_on:%d %b}.", "/learn/library" if loan.student_id else "")
    return count
