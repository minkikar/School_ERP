"""Spreadsheet and PDF output."""

import csv
import io
import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import Response
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def safe_cell(value: Any) -> Any:
    """Spreadsheets run text that starts with = + - or @ as a formula, so such text is quoted."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"[+-][\d ]+", value):
        return f"'{value}"
    return value


def file_name(title: str, extension: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "export"
    return f"{stem}-{date.today():%Y-%m-%d}.{extension}"


def attachment(name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}


def table_response(title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]], kind: str) -> Response:
    if kind == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(headers)
        writer.writerows([[safe_cell(v) for v in row] for row in rows])
        return Response(buffer.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=attachment(file_name(title, "csv")))

    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill

    book = Workbook(write_only=True)
    sheet = book.create_sheet(re.sub(r"[\[\]:*?/\\]", " ", title)[:31])
    sheet.freeze_panes = "A2"
    for index, header in enumerate(headers):
        longest = max([len(str(header)), *(len(str(r[index] or "")) for r in rows[:200])], default=10)
        sheet.column_dimensions[chr(65 + index) if index < 26 else f"A{chr(65 + index - 26)}"].width = min(longest + 3, 48)
    head = []
    for header in headers:
        cell = WriteOnlyCell(sheet, value=header)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4D3F")
        head.append(cell)
    sheet.append(head)
    for row in rows:
        sheet.append([safe_cell(v) for v in row])
    output = io.BytesIO()
    book.save(output)
    return Response(output.getvalue(), media_type=XLSX, headers=attachment(file_name(title, "xlsx")))


def rupees(paise: int | None, symbol: bool = True) -> str:
    """12345600 -> ₹1,23,456.00, grouped the Indian way."""
    value = int(paise or 0)
    sign, whole, part = "-" if value < 0 else "", str(abs(value) // 100), abs(value) % 100
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}{'₹' if symbol else ''}{','.join([*groups, tail])}.{part:02d}"


_UNITS = ("", "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen")
_ONES = ["", *_UNITS[1].split()]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def in_words(number: int) -> str:
    """Indian numbering, as printed on receipts: 'one lakh twenty thousand'."""
    if number == 0:
        return "zero"
    words = []
    for size, name in ((10_000_000, "crore"), (100_000, "lakh"), (1_000, "thousand"), (100, "hundred")):
        if number >= size:
            words.append(f"{in_words(number // size)} {name}")
            number %= size
    if number:
        words.append(_ONES[number] if number < 20 else f"{_TENS[number // 10]} {_ONES[number % 10]}".strip())
    return " ".join(words)


def _date(value: Any, pattern: str = "%d %b %Y") -> str:
    if isinstance(value, str) and value:
        value = datetime.fromisoformat(value)
    return value.strftime(pattern) if value else ""


@lru_cache
def templates() -> Environment:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(default=True), undefined=StrictUndefined)
    env.filters |= {"rupees": rupees, "date": _date, "words": lambda paise: in_words(int(paise or 0) // 100),
                    "label": lambda v: str(v or "").replace("_", " ").capitalize()}
    return env


def render_pdf(template: str, **data: Any) -> bytes:
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    html = templates().get_template(f"pdf/{template}").render(now=datetime.now(UTC), **data)
    # Only inline data. A template or a stored value can't make the server open a file or a web address.
    return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={"data"})).write_pdf()  # type: ignore[no-any-return]


def warm_up() -> None:
    """The first PDF of a process loads fonts, which takes seconds. Done at start-up, so no cashier waits for it."""
    from weasyprint import HTML

    HTML(string="<style>body{font-family:'Noto Sans','Noto Sans Devanagari',sans-serif}</style><p>Satrika ₹ सत्रिका</p>").write_pdf()


def pdf_response(title: str, content: bytes, inline: bool = True) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'{disposition}; filename="{file_name(title, "pdf")}"', "Cache-Control": "no-store"})
