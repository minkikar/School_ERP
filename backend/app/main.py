import logging
import threading
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from importlib import import_module

from fastapi import FastAPI, Request, Response
from sqlalchemy import text

import app.models  # noqa: F401
from app.core import cache, errors
from app.core.config import settings
from app.core.db import app_engine
from app.core.export import warm_up

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("satrika.request")

DESCRIPTION = """
School ERP and learning management API.

* Sign in with `POST /api/v1/auth/login` and send the access token as a Bearer token.
* The school always comes from the signed-in session. No endpoint accepts a school id.
* Money is in whole paise. Dates are ISO 8601.
* Errors look like `{"error": {"code", "message", "fields", "request_id"}}`.
"""

@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.environment != "test":
        threading.Thread(target=warm_up, daemon=True, name="warm-up").start()
    yield


app = FastAPI(title="Satrika API", version="1.0.0", description=DESCRIPTION, docs_url="/docs", redoc_url=None, lifespan=lifespan,
              openapi_url="/openapi.json", swagger_ui_parameters={"persistAuthorization": False})
errors.install(app)

ROUTERS = (
    "identity.router", "identity.privacy", "tenancy.router", "academics.router", "people.router", "admissions.router", "attendance.router",
    "timetable.router", "fees.router", "exams.router", "hr.router", "library.router", "transport.router", "inventory.router",
    "hostel.router", "canteen.router", "front_office.router", "events.router", "welfare.router", "communication.router",
    "documents.router", "lms.router", "portal.router", "reports.router", "onboarding.router", "platform.router", "platform.public",
)
for name in ROUTERS:
    app.include_router(import_module(f"app.modules.{name}").router, prefix="/api/v1")

HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()", "Cross-Origin-Opener-Policy": "same-origin",
}
MAX_BODY = (settings.max_video_mb + 5) * 1024 * 1024


@app.middleware("http")
async def wrap(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    request.state.request_id = request_id = uuid.uuid4().hex[:12]
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return Response(status_code=413)
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    for header, value in HEADERS.items():
        response.headers.setdefault(header, value)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        # Only the path is logged. Query strings can hold names and phone numbers.
        level = logging.WARNING if elapsed > 1500 or response.status_code >= 500 else logging.INFO
        log.log(level, "%s %s %s %.0fms %s", request.method, request.url.path, response.status_code, elapsed, request_id)
    return response


@app.get("/health/live", tags=["Health"])
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
def ready(response: Response) -> dict[str, str]:
    from app.core import storage

    def database() -> None:
        with app_engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    checks: dict[str, Callable[[], object]] = {
        "database": database, "redis": cache.client.ping, "storage": lambda: storage.client.bucket_exists(settings.s3_bucket)}
    result = {}
    for name, check in checks.items():
        try:
            check()
            result[name] = "ok"
        except Exception:
            log.exception("%s is not ready", name)
            result[name], response.status_code = "unavailable", 503
    return result
