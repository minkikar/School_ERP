import datetime as dt
import uuid

from sqlalchemy import Boolean, Date, Index, Integer, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, long_text, moment, money, string


class BookCategory(TenantEntity):
    __tablename__ = "book_categories"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)


class Book(TenantEntity):
    __tablename__ = "books"
    __table_args__ = (Index("ix_books_title_search", "title", postgresql_using="gin",
                            postgresql_ops={"title": "gin_trgm_ops"}),)

    title: Mapped[str] = string(240)
    author: Mapped[str] = string(200, default="")
    isbn: Mapped[str | None] = string(20, null=True, index=True, label="ISBN")
    publisher: Mapped[str] = string(160, default="")
    edition: Mapped[str] = string(40, default="")
    language: Mapped[str] = string(40, default="English")
    category_id: Mapped[uuid.UUID | None] = fk("book_categories", null=True)
    shelf: Mapped[str] = string(40, default="")
    description: Mapped[str] = long_text(null=False, default="")


class BookCopy(TenantEntity):
    __tablename__ = "book_copies"
    __table_args__ = (UniqueConstraint("tenant_id", "accession_no"),)

    book_id: Mapped[uuid.UUID] = fk("books", ondelete="CASCADE")
    accession_no: Mapped[str] = string(30, label="Accession number")
    status: Mapped[str] = choice("available", "issued", "reserved", "lost", "damaged", "withdrawn",
                                 default="available", index=True)
    price_paise: Mapped[int] = money(label="Price")
    acquired_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)


class Loan(TenantEntity):
    __tablename__ = "library_loans"
    __table_args__ = (Index("uq_library_loans_open", "copy_id", unique=True, postgresql_where=text("returned_on IS NULL")),)

    copy_id: Mapped[uuid.UUID] = fk("book_copies")
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True)
    employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    issued_on: Mapped[dt.date] = mapped_column(Date)
    due_on: Mapped[dt.date] = mapped_column(Date, index=True)
    returned_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    renewals: Mapped[int] = mapped_column(Integer, default=0)
    fine_paise: Mapped[int] = money()
    fine_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    condition_note: Mapped[str] = string(200, default="")
    issued_by: Mapped[uuid.UUID | None] = fk("users", null=True)


class Reservation(TenantEntity):
    __tablename__ = "library_reservations"

    book_id: Mapped[uuid.UUID] = fk("books", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID | None] = fk("students", null=True, ondelete="CASCADE")
    employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True, ondelete="CASCADE")
    status: Mapped[str] = choice("waiting", "ready", "fulfilled", "cancelled", default="waiting", index=True)
    copy_id: Mapped[uuid.UUID | None] = fk("book_copies", null=True)
    ready_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    notified_at: Mapped[dt.datetime | None] = moment()
