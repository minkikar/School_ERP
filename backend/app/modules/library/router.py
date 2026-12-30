import uuid
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, not_found
from app.core.sequence import next_numbers
from app.modules.library import service
from app.modules.library.models import Book, BookCategory, BookCopy, Loan, Reservation
from app.modules.people.models import Employee, Student

router = APIRouter()
TAG = ["Library"]
describe(BookCategory, lambda t: t.name, ("name",))
describe(Book, lambda t: t.title, ("title", "author", "isbn"), "library.read")
describe(BookCopy, lambda t: t.accession_no, ("accession_no",), "library.read")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Issue(Body):
    accession_no: Annotated[str, Field(min_length=1, max_length=30)]
    student_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None


class Return(Body):
    condition: Literal["good", "damaged", "lost"] = "good"
    note: Annotated[str, Field(max_length=200)] = ""
    fine_paid: bool = False


class Reserve(Body):
    book_id: uuid.UUID
    student_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None


class Copies(Body):
    count: Annotated[int, Field(ge=1, le=100)]
    price_paise: Annotated[int, Field(ge=0, le=10_000_000)] = 0


@router.get("/library/summary", tags=TAG, dependencies=[require("library.read")])
def summary(db: Db) -> dict[str, Any]:
    today = date.today()
    copies = dict(db.execute(select(BookCopy.status, func.count()).group_by(BookCopy.status)).tuples().all())
    popular = [{"title": t, "loans": n} for t, n in db.execute(select(Book.title, func.count(Loan.id)).join(BookCopy, BookCopy.book_id == Book.id).join(Loan, Loan.copy_id == BookCopy.id)
               .where(Loan.issued_on >= today - timedelta(days=180)).group_by(Book.id, Book.title).order_by(func.count(Loan.id).desc()).limit(8))]
    return {"titles": db.scalar(select(func.count(Book.id))), "copies": copies, "on_loan": db.scalar(select(func.count(Loan.id)).where(Loan.returned_on.is_(None))),
            "overdue": db.scalar(select(func.count(Loan.id)).where(Loan.returned_on.is_(None), Loan.due_on < today)), "due_today": db.scalar(select(func.count(Loan.id)).where(Loan.returned_on.is_(None), Loan.due_on == today)),
            "waiting": db.scalar(select(func.count(Reservation.id)).where(Reservation.status == "waiting")), "issued_today": db.scalar(select(func.count(Loan.id)).where(Loan.issued_on == today)), "popular": popular}


@router.get("/library/catalogue", tags=TAG, dependencies=[require("library.read")])
def catalogue(db: Db, q: str = "", category_id: uuid.UUID | None = None, limit: int = 60) -> list[dict[str, Any]]:
    return search_books(db, q, category_id, min(limit, 200))


def search_books(db: Session, q: str, category_id: uuid.UUID | None, limit: int) -> list[dict[str, Any]]:
    total, free = func.count(BookCopy.id), func.count(BookCopy.id).filter(BookCopy.status == "available")
    query = select(Book, BookCategory.name, total, free).outerjoin(BookCopy, BookCopy.book_id == Book.id).outerjoin(BookCategory, BookCategory.id == Book.category_id).group_by(Book.id, BookCategory.name)
    if q.strip():
        needle = f"%{q.strip()}%"
        query = query.where(or_(Book.title.ilike(needle), Book.author.ilike(needle), Book.isbn.ilike(needle)))
    if category_id:
        query = query.where(Book.category_id == category_id)
    return [row_dict(b) | {"category": c, "copies": n, "available": a} for b, c, n, a in db.execute(query.order_by(Book.title).limit(limit))]


@router.post("/library/books/{book_id}/copies", tags=TAG, status_code=201, dependencies=[require("library.write")])
def add_copies(book_id: uuid.UUID, body: Copies, db: Db) -> list[dict[str, Any]]:
    if db.get(Book, book_id) is None:
        raise not_found("Book")
    rows = [BookCopy(book_id=book_id, accession_no=n, price_paise=body.price_paise, acquired_on=date.today()) for n in next_numbers(db, "accession", body.count)]
    db.add_all(rows)
    db.flush()
    return [row_dict(r) for r in rows]


@router.get("/library/loans", tags=TAG, dependencies=[require("library.read")])
def list_loans(db: Db, state: Literal["open", "overdue", "returned"] = "open", student_id: uuid.UUID | None = None, q: str = "") -> list[dict[str, Any]]:
    where: list[Any] = {"open": [Loan.returned_on.is_(None)], "overdue": [Loan.returned_on.is_(None), Loan.due_on < date.today()], "returned": [Loan.returned_on.is_not(None)]}[state]
    if student_id:
        where.append(Loan.student_id == student_id)
    if q.strip():
        needle = f"%{q.strip()}%"
        where.append(or_(Book.title.ilike(needle), BookCopy.accession_no.ilike(needle), Student.full_name.ilike(needle), Employee.full_name.ilike(needle)))
    return service.loans(db, *where)


@router.post("/library/issue", tags=TAG, status_code=201, dependencies=[require("library.circulate")])
def issue(body: Issue, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.issue(db, ctx, body.accession_no, body.student_id, body.employee_id))


@router.post("/library/loans/{loan_id}/return", tags=TAG, dependencies=[require("library.circulate")])
def give_back(loan_id: uuid.UUID, body: Return, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.give_back(db, ctx, loan_id, body.condition, body.note, body.fine_paid))


@router.post("/library/loans/{loan_id}/renew", tags=TAG, dependencies=[require("library.circulate")])
def renew(loan_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.renew(db, ctx, loan_id))


@router.post("/library/loans/{loan_id}/fine-paid", tags=TAG, dependencies=[require("library.circulate")])
def fine_paid(loan_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
    from app.core.audit import audit

    loan = db.scalars(select(Loan).where(Loan.id == loan_id).with_for_update()).first()
    if loan is None or not loan.returned_on or loan.fine_paid:
        raise conflict("There is no fine to collect.")
    loan.fine_paid = True
    audit(db, ctx, "library.fine", "library_loans", loan.id, summary="Library fine collected")
    db.flush()
    return row_dict(loan)


@router.get("/library/reservations", tags=TAG, dependencies=[require("library.read")])
def reservations(db: Db) -> list[dict[str, Any]]:
    return [row_dict(r) | {"title": t, "borrower": s or e, "accession_no": n} for r, t, s, e, n in db.execute(
        select(Reservation, Book.title, Student.full_name, Employee.full_name, BookCopy.accession_no).join(Book, Book.id == Reservation.book_id).outerjoin(Student, Student.id == Reservation.student_id)
        .outerjoin(Employee, Employee.id == Reservation.employee_id).outerjoin(BookCopy, BookCopy.id == Reservation.copy_id).where(Reservation.status.in_(("waiting", "ready"))).order_by(Reservation.created_at))]


@router.post("/library/reservations", tags=TAG, status_code=201, dependencies=[require("library.circulate")])
def reserve(body: Reserve, db: Db, ctx: Member) -> dict[str, Any]:
    return row_dict(service.reserve(db, ctx, body.book_id, body.student_id, body.employee_id))


def _copy_rules(db: Session, ctx: Ctx, obj: BookCopy, values: dict[str, Any]) -> None:
    on_loan = db.scalar(select(Loan.id).where(Loan.copy_id == obj.id, Loan.returned_on.is_(None)))
    if on_loan and values.get("status") not in (None, "issued"):
        raise conflict("This copy is on loan. Record its return first.")
    if not on_loan and values.get("status") == "issued":
        raise conflict("Use “Issue a book” to lend this copy.")


register(router, Resource("books", Book, "Book", "/library/books", "library.read", "library.write", search=("title", "author", "isbn"), order="title", filters=("language",),
                          columns=("title", "author", "isbn", "category_id", "shelf")))
register(router, Resource("book_copies", BookCopy, "Book copy", "/library/copies", "library.read", "library.write", plural="Book copies", search=("accession_no",), order="accession_no", filters=("status",),
                          before_save=_copy_rules, columns=("accession_no", "book_id", "status", "price_paise", "acquired_on")))
register(router, Resource("book_categories", BookCategory, "Book category", "/library/categories", "library.read", "library.write", plural="Book categories", search=("name",), order="name", columns=("name",)))
