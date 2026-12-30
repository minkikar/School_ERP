import logging
import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from starlette.exceptions import HTTPException

log = logging.getLogger("satrika.errors")


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.fields = status, code, message, fields or {}


def not_found(what: str = "Record") -> AppError:
    return AppError(404, "not_found", f"{what} not found.")


def forbidden(message: str = "You do not have permission to do this.") -> AppError:
    return AppError(403, "forbidden", message)


def conflict(message: str, code: str = "conflict") -> AppError:
    return AppError(409, code, message)


def invalid(message: str, **fields: str) -> AppError:
    return AppError(422, "invalid", message, fields)


def _body(request: Request, status: int, code: str, message: str, fields: dict[str, str] | None = None) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    if request_id := getattr(request.state, "request_id", None):
        error["request_id"] = request_id
    return JSONResponse({"error": error}, status_code=status)


_FRIENDLY = {
    "missing": "This is required.",
    "uuid_parsing": "Choose a value from the list.",
    "date_from_datetime_parsing": "Enter a valid date.",
    "int_parsing": "Enter a whole number.",
    "decimal_parsing": "Enter a number.",
}


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return _body(request, exc.status, exc.code, exc.message, exc.fields)

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException) -> JSONResponse:
        return _body(request, exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for item in exc.errors():
            path = ".".join(str(p) for p in item["loc"] if p not in ("body", "query", "path")) or "form"
            fields[path] = _FRIENDLY.get(item["type"], item["msg"].removeprefix("Value error, "))
        return _body(request, 422, "invalid", "Check the highlighted fields.", fields)

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError) -> JSONResponse:
        state = getattr(exc.orig, "sqlstate", "")
        detail = str(getattr(getattr(exc.orig, "diag", None), "message_detail", "") or "")
        if state == "23505":
            columns = re.search(r"\((.+?)\)=", detail)
            names = [c.strip() for c in columns.group(1).split(",")] if columns else []
            names = [n for n in names if n != "tenant_id"]
            label = " and ".join(n.removesuffix("_id").replace("_", " ") for n in names) or "value"
            return _body(request, 409, "duplicate", f"Another record already uses this {label}.",
                         {n: "Already in use." for n in names})
        if state == "23503":
            if "still referenced" in detail:
                return _body(request, 409, "in_use", "Other records depend on this one, so it can't be deleted.")
            return _body(request, 422, "invalid_reference", "A selected record no longer exists.")
        if state in ("23514", "23502", "23P01"):
            return _body(request, 422, "invalid", "Some values are not allowed together. Check the form.")
        log.exception("Unhandled integrity error")
        return _body(request, 409, "conflict", "The change conflicts with existing data.")

    @app.exception_handler(DataError)
    async def _data(request: Request, exc: DataError) -> JSONResponse:
        log.warning("Data error: %s", exc.orig)
        return _body(request, 422, "invalid", "A value is too long or in the wrong format.")

    @app.exception_handler(OperationalError)
    async def _operational(request: Request, exc: OperationalError) -> JSONResponse:
        log.exception("Database unavailable")
        return _body(request, 503, "unavailable", "The database is not responding. Try again shortly.")

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return _body(request, 500, "server_error", "Something went wrong on our side. The error was logged.")
