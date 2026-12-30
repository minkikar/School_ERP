"""The register: one implementation of list, read, create, update, delete, import and export.

Straightforward records (books, vehicles, rooms...) are declared as a ``Resource`` and get validated,
audited, school-scoped endpoints plus a description the web app uses to draw tables and forms. Workflows
with rules of their own (attendance, fees, results...) have their own services and do not use this.
"""

import csv
import datetime as dt
import io
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, ValidationError, create_model
from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, Numeric, Select, Text, Time, Uuid, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.core.audit import audit, changes_of
from app.core.context import Ctx, Db, Member, require
from app.core.errors import forbidden, invalid, not_found

Hook = Callable[[Session, Ctx, Any, dict[str, Any]], None]
AUTOMATIC = {"id", "tenant_id", "created_at", "updated_at", "deleted_at"}
PHONE = r"^\+?[0-9][0-9 \-]{7,17}$"
MAX_EXPORT, MAX_IMPORT = 20_000, 2_000


@dataclass
class Resource:
    key: str
    model: Any
    label: str
    path: str
    read: str
    write: str | None
    search: Sequence[str] = ()
    filters: Sequence[str] = ()
    order: str = "-created_at"
    columns: Sequence[str] = ()
    hidden: Sequence[str] = ()
    readonly: Sequence[str] = ()
    plural: str = ""
    scope: Callable[[Session, Ctx, Select[Any]], Select[Any]] | None = None
    before_save: Hook | None = None
    after_save: Hook | None = None
    before_delete: Callable[[Session, Ctx, Any], None] | None = None
    actions: frozenset[str] = frozenset({"create", "update", "delete", "import"})
    help: str = ""
    schemas: dict[str, type[BaseModel]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.plural = self.plural or f"{self.label}s"


RESOURCES: dict[str, Resource] = {}
# table name -> how to describe one of its rows in a dropdown or a table cell
LABELS: dict[str, Callable[[Any], Any]] = {}
LABEL_SEARCH: dict[str, Sequence[str]] = {}
LOOKUP_PERMISSION: dict[str, str] = {}


def describe(model: Any, label: Callable[[Any], Any], search: Sequence[str], permission: str = "") -> None:
    LABELS[model.__tablename__] = label
    LABEL_SEARCH[model.__tablename__] = search
    if permission:
        LOOKUP_PERMISSION[model.__tablename__] = permission


def title_of(name: str) -> str:
    return name.removesuffix("_paise").removesuffix("_id").replace("_", " ").capitalize()


def column_label(column: Any) -> str:
    return str(column.info.get("label") or title_of(column.name))


def _kind(column: Any) -> str:
    if explicit := column.info.get("kind"):
        return str(explicit)
    if column.info.get("choices"):
        return "choice"
    if "fk" in column.info:
        return "reference"
    kinds: tuple[tuple[type, str], ...] = (
        (Boolean, "boolean"), (BigInteger, "integer"), (Integer, "integer"), (Numeric, "decimal"), (DateTime, "datetime"),
        (Date, "date"), (Time, "time"), (JSONB, "json"), (Uuid, "id"), (Text, "long_text"))
    return next((name for kind, name in kinds if isinstance(column.type, kind)), "text")


def _python_type(column: Any) -> Any:
    if choices := column.info.get("choices"):
        return Literal[tuple(choices)]
    kind = _kind(column)
    if kind == "email":
        return EmailStr
    if kind == "phone":
        return Annotated[str, StringConstraints(strip_whitespace=True, pattern=PHONE)]
    if kind == "json":
        return Any
    if kind == "weekday":
        return Annotated[int, Query(ge=0, le=6)]
    python = column.type.python_type
    if python is str:
        size = getattr(column.type, "length", None) or 20_000
        required = not column.nullable and column.default is None
        return Annotated[str, StringConstraints(strip_whitespace=True, max_length=size, min_length=1 if required else 0)]
    return python


def writable_columns(resource: Resource) -> list[Any]:
    skip = AUTOMATIC | set(resource.hidden) | set(resource.readonly)
    return [c for c in resource.model.__table__.columns if c.name not in skip and not c.info.get("readonly")]


def _default(column: Any) -> Any:
    if column.default is None:
        return ... if not column.nullable else None
    value = column.default.arg
    return value({}) if callable(value) else value


def _build_schemas(resource: Resource) -> None:
    config = ConfigDict(extra="forbid")
    name = "".join(part.capitalize() for part in resource.key.split("_"))
    create, update = {}, {}
    for column in writable_columns(resource):
        python = _python_type(column)
        create[column.name] = (python | None if column.nullable else python, _default(column))
        update[column.name] = (python | None if column.nullable else python, None)
    resource.schemas["create"] = create_model(f"{name}Create", __config__=config, **create)  # type: ignore[call-overload]
    resource.schemas["update"] = create_model(f"{name}Update", __config__=config, **update)  # type: ignore[call-overload]


def to_json(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    return value


def hidden_for(ctx: Ctx, resource: Resource) -> set[str]:
    hidden = {"tenant_id", "deleted_at", *resource.hidden}
    if not ctx.can("students.sensitive"):
        hidden |= {c.name for c in resource.model.__table__.columns if c.info.get("sensitive")}
    return hidden


def row_dict(obj: Any, hidden: Iterable[str] = ("tenant_id", "deleted_at")) -> dict[str, Any]:
    skip = set(hidden)
    return {c.name: to_json(getattr(obj, c.name)) for c in obj.__table__.columns if c.name not in skip}


def labels_for(db: Session, table: str, ids: Iterable[Any]) -> dict[uuid.UUID, str]:
    from app.models import MODELS

    wanted = {i for i in ids if i}
    if not wanted or table not in LABELS:
        return {}
    model = MODELS[table]
    return {row[0]: str(row[1]) for row in db.execute(
        select(model.id, LABELS[table](model)).where(model.id.in_(wanted)))}


def with_labels(db: Session, model: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds {"labels": {"class_id": "Class 10"}} so the browser never has to look names up one by one."""
    for row in rows:
        row["labels"] = {}
    for column in model.__table__.columns:
        if "fk" not in column.info or column.name == "tenant_id":
            continue
        found = labels_for(db, column.info["fk"][0], [uuid.UUID(r[column.name]) for r in rows if r.get(column.name)])
        for row in rows:
            if row.get(column.name):
                row["labels"][column.name] = found.get(uuid.UUID(row[column.name]), "")
    return rows


def check_references(db: Session, model: Any, values: dict[str, Any]) -> None:
    """Friendly message for a bad reference. The composite foreign keys are the real guarantee."""
    from app.models import MODELS

    for column in model.__table__.columns:
        value = values.get(column.name)
        if value is None or "fk" not in column.info or column.name == "tenant_id":
            continue
        target = MODELS[column.info["fk"][0]]
        if db.scalar(select(target.id).where(target.id == value)) is None:
            raise invalid("A selected record was not found.", **{column.name: "Choose a value from the list."})


def base_query(db: Session, ctx: Ctx, resource: Resource) -> Select[Any]:
    query = select(resource.model)
    if hasattr(resource.model, "deleted_at"):
        query = query.where(resource.model.deleted_at.is_(None))
    return resource.scope(db, ctx, query) if resource.scope else query


def apply_filters(resource: Resource, query: Select[Any], params: Any) -> Select[Any]:
    table = resource.model.__table__.columns
    if text_query := (params.get("q") or "").strip():
        needle = f"%{text_query.replace('%', '').replace('_', ' ')[:80]}%"
        query = query.where(or_(*(table[name].ilike(needle) for name in resource.search))) if resource.search else query
    for name in {*resource.filters, *(c.name for c in table if "fk" in c.info)}:
        if raw := params.get(name):
            values = [_convert(table[name], v) for v in raw.split(",") if v]
            query = query.where(table[name].in_(values))
    for name in table.keys():  # noqa: SIM118 - a ColumnCollection iterates over columns, not names
        if isinstance(table[name].type, Date | DateTime):
            if low := params.get(f"{name}_from"):
                query = query.where(table[name] >= _convert(table[name], low))
            if high := params.get(f"{name}_to"):
                end = _convert(table[name], high)
                if isinstance(table[name].type, DateTime) and len(high) <= 10:
                    end += dt.timedelta(days=1)
                    query = query.where(table[name] < end)
                else:
                    query = query.where(table[name] <= end)
    return query


def _convert(column: Any, raw: Any) -> Any:
    try:
        python = column.type.python_type
        if python is uuid.UUID:
            return uuid.UUID(str(raw))
        if python is bool:
            return str(raw).strip().lower() in ("true", "1", "yes", "y")
        if python is dt.datetime:
            moment = dt.datetime.fromisoformat(str(raw))
            return moment if moment.tzinfo else moment.replace(tzinfo=dt.UTC)
        if python in (dt.date, dt.time):
            return python.fromisoformat(str(raw))
        return python(raw)
    except (ValueError, InvalidOperation) as exc:
        raise invalid("A filter has a value in the wrong format.", **{column.name: "Wrong format."}) from exc


def apply_sort(resource: Resource, query: Select[Any], sort: str | None) -> Select[Any]:
    table = resource.model.__table__.columns
    parts = [p for p in (sort or resource.order).split(",") if p.lstrip("-") in table]
    ordering = [table[p.lstrip("-")].desc() if p.startswith("-") else table[p].asc() for p in parts]
    return query.order_by(*ordering, resource.model.id)


def paginate(db: Session, query: Select[Any], page: int, size: int) -> tuple[list[Any], int]:
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    return list(db.scalars(query.limit(size).offset((page - 1) * size))), total


def page_body(rows: list[Any], total: int, page: int, size: int) -> dict[str, Any]:
    return {"items": rows, "total": total, "page": page, "page_size": size, "pages": max(1, -(-total // size))}


def fetch(db: Session, ctx: Ctx, resource: Resource, record_id: uuid.UUID, *, lock: bool = False) -> Any:
    query = base_query(db, ctx, resource).where(resource.model.id == record_id)
    obj = db.scalar(query.with_for_update() if lock else query)
    if obj is None:
        raise not_found(resource.label)
    return obj


def create_row(db: Session, ctx: Ctx, resource: Resource, values: dict[str, Any]) -> Any:
    check_references(db, resource.model, values)
    obj = resource.model(**values)
    if resource.before_save:
        resource.before_save(db, ctx, obj, values)
    db.add(obj)
    db.flush()
    if resource.after_save:
        resource.after_save(db, ctx, obj, values)
    audit(db, ctx, f"{resource.key}.create", resource.model.__tablename__, obj.id, summary=f"Added {resource.label.lower()}")
    return obj


def fields_of(resource: Resource, ctx: Ctx) -> list[dict[str, Any]]:
    editable = {c.name for c in writable_columns(resource)}
    hidden = hidden_for(ctx, resource) | {"id"}
    fields = []
    for column in resource.model.__table__.columns:
        if column.name in hidden:
            continue
        item: dict[str, Any] = {
            "name": column.name, "label": column_label(column), "kind": _kind(column), "editable": column.name in editable,
            "required": column.name in editable and _default(column) is ...}
        if choices := column.info.get("choices"):
            item["choices"] = list(choices)
        if "fk" in column.info:
            item["reference"] = column.info["fk"][0]
        if text_help := column.info.get("help"):
            item["help"] = text_help
        if size := getattr(column.type, "length", None):
            item["max_length"] = size
        default = None if _default(column) is ... else to_json(_default(column))
        if default is not None:
            item["default"] = default
        fields.append(item)
    return fields


def describe_resources(ctx: Ctx) -> list[dict[str, Any]]:
    return [{
        "key": r.key, "label": r.label, "plural": r.plural, "path": f"/api/v1{r.path}", "help": r.help,
        "columns": list(r.columns), "filters": list(r.filters), "search": bool(r.search), "order": r.order,
        "actions": sorted(r.actions) if r.write and ctx.can(r.write) else [], "fields": fields_of(r, ctx),
    } for r in RESOURCES.values() if ctx.can(r.read)]


def export_rows(db: Session, ctx: Ctx, resource: Resource, params: Any) -> tuple[list[str], list[list[Any]]]:
    query = apply_sort(resource, apply_filters(resource, base_query(db, ctx, resource), params), params.get("sort"))
    hidden = hidden_for(ctx, resource) | {"id", "updated_at"}
    columns = [c for c in resource.model.__table__.columns if c.name not in hidden and _kind(c) not in ("json", "id")]
    objects = list(db.scalars(query.limit(MAX_EXPORT)))
    rows = with_labels(db, resource.model, [row_dict(o) for o in objects])
    table = []
    for row in rows:
        cells = []
        for column in columns:
            value = row.get(column.name)
            if "fk" in column.info:
                value = row["labels"].get(column.name, "")
            elif _kind(column) == "money" and value is not None:
                value = value / 100
            cells.append(value)
        table.append(cells)
    return [column_label(c) for c in columns], table


def read_upload(upload: UploadFile) -> list[dict[str, str]]:
    """Rows of a CSV or XLSX file as {header: text}."""
    raw = upload.file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise invalid("The file is larger than 5 MB.", file="Too large.")
    grid: list[list[str]]
    if (upload.filename or "").lower().endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            sheet = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active
            grid = [["" if v is None else (v.date().isoformat() if isinstance(v, dt.datetime) else str(v)) for v in row]
                    for row in sheet.iter_rows(values_only=True, max_row=MAX_IMPORT + 2)]  # type: ignore[union-attr]
        except Exception as exc:
            raise invalid("This file could not be read as a spreadsheet.", file="Not a valid .xlsx file.") from exc
    else:
        try:
            grid = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        except UnicodeDecodeError as exc:
            raise invalid("Save the file as CSV UTF-8 or XLSX.", file="Unsupported text encoding.") from exc
    grid = [row for row in grid if any(cell.strip() for cell in row)]
    if len(grid) < 2:
        raise invalid("The file has no data rows.", file="Nothing to import.")
    if len(grid) - 1 > MAX_IMPORT:
        raise invalid(f"Import at most {MAX_IMPORT:,} rows at a time.", file="Too many rows.")
    headers = [cell.strip() for cell in grid[0]]
    return [{h: (row[i].strip() if i < len(row) else "") for i, h in enumerate(headers) if h} for row in grid[1:]]


def import_rows(db: Session, ctx: Ctx, resource: Resource, upload: UploadFile, commit: bool) -> dict[str, Any]:
    from app.models import MODELS

    rows = read_upload(upload)
    columns = {column_label(c).lower(): c for c in writable_columns(resource)}
    columns |= {c.name.lower(): c for c in writable_columns(resource)}
    unknown = [h for h in rows[0] if h.lower() not in columns]
    names: dict[str, dict[str, uuid.UUID]] = {}
    errors, preview, valid = [], [], []
    for number, row in enumerate(rows, 2):
        values: dict[str, Any] = {}
        problems: dict[str, str] = {}
        for header, raw in row.items():
            column = columns.get(header.lower())
            if column is None or raw == "":
                continue
            if "fk" in column.info:
                table = column.info["fk"][0]
                if table not in names:
                    model = MODELS[table]
                    names[table] = {str(label).lower(): key for key, label in db.execute(
                        select(model.id, LABELS[table](model)))} if table in LABELS else {}
                if (match := names[table].get(raw.lower())) is None:
                    problems[header] = f"“{raw}” was not found"
                else:
                    values[column.name] = match
            elif _kind(column) == "money":
                try:
                    values[column.name] = int(Decimal(raw.replace(",", "").replace("₹", "")) * 100)
                except InvalidOperation:
                    problems[header] = "Enter an amount in rupees"
            elif column.info.get("choices"):
                values[column.name] = raw.lower().replace(" ", "_")
            elif _kind(column) == "boolean":
                values[column.name] = raw.lower() in ("yes", "true", "1", "y")
            else:
                values[column.name] = raw
        try:
            parsed = resource.schemas["create"](**values)
        except ValidationError as exc:
            problems |= {title_of(str(e["loc"][0])): e["msg"] for e in exc.errors() if title_of(str(e["loc"][0])) not in problems}
        else:
            if not problems:
                valid.append((number, parsed.model_dump()))
        if problems:
            errors.append({"row": number, "problems": problems})
        elif len(preview) < 10:
            preview.append({"row": number, "values": row})
    created = 0
    if commit and not errors:
        for number, values in valid:
            try:
                with db.begin_nested():
                    create_row(db, ctx, resource, values)
                created += 1
            except Exception as exc:
                message = getattr(exc, "message", "") or "This row conflicts with an existing record"
                errors.append({"row": number, "problems": {"Row": message}})
        if errors:
            raise invalid(f"Row {errors[0]['row']}: {next(iter(errors[0]['problems'].values()))}. Nothing was imported.")
    return {"rows": len(rows), "valid": len(valid), "created": created, "errors": errors[:200],
            "error_count": len(errors), "preview": preview, "ignored_columns": unknown}


def register(router: APIRouter, resource: Resource) -> Resource:
    """Adds the endpoints. Call after any custom routes that share the same path prefix."""
    _build_schemas(resource)
    RESOURCES[resource.key] = resource
    prefix, tags = resource.path, [resource.path.strip("/").split("/")[0].replace("-", " ").capitalize()]
    create_schema, update_schema = resource.schemas["create"], resource.schemas["update"]
    model = resource.model

    @router.get(prefix, tags=tags, name=f"List {resource.plural.lower()}", dependencies=[require(resource.read)])
    def list_records(request: Request, db: Db, ctx: Member, page: Annotated[int, Query(ge=1)] = 1,
                     page_size: Annotated[int, Query(ge=1, le=200)] = 25, sort: str | None = None,
                     q: str | None = None) -> dict[str, Any]:
        query = apply_sort(resource, apply_filters(resource, base_query(db, ctx, resource), request.query_params), sort)
        objects, total = paginate(db, query, page, page_size)
        hidden = hidden_for(ctx, resource)
        rows = with_labels(db, model, [row_dict(o, hidden) for o in objects])
        return page_body(rows, total, page, page_size)

    @router.get(f"{prefix}/export", tags=tags, name=f"Export {resource.plural.lower()}", dependencies=[require(resource.read)])
    def export_records(request: Request, db: Db, ctx: Member, format: Literal["xlsx", "csv"] = "xlsx") -> Response:
        from app.core.export import table_response

        headers, rows = export_rows(db, ctx, resource, request.query_params)
        audit(db, ctx, f"{resource.key}.export", model.__tablename__, summary=f"Exported {len(rows)} rows")
        return table_response(resource.plural, headers, rows, format)

    @router.get(f"{prefix}/{{record_id}}", tags=tags, name=f"Read {resource.label.lower()}", dependencies=[require(resource.read)])
    def read_record(record_id: uuid.UUID, db: Db, ctx: Member) -> dict[str, Any]:
        obj = fetch(db, ctx, resource, record_id)
        return with_labels(db, model, [row_dict(obj, hidden_for(ctx, resource))])[0]

    if resource.write is None:
        return resource
    guard = [require(resource.write)]

    if "create" in resource.actions:
        @router.post(prefix, tags=tags, status_code=201, name=f"Add {resource.label.lower()}", dependencies=guard)
        def create_record(body: create_schema, db: Db, ctx: Member) -> dict[str, Any]:  # type: ignore[valid-type]
            values = _strip_sensitive(ctx, resource, body.model_dump())  # type: ignore[attr-defined]
            obj = create_row(db, ctx, resource, values)
            return with_labels(db, model, [row_dict(obj, hidden_for(ctx, resource))])[0]

    if "import" in resource.actions and "create" in resource.actions:
        @router.post(f"{prefix}/import", tags=tags, name=f"Import {resource.plural.lower()}", dependencies=guard)
        def import_records(db: Db, ctx: Member, file: Annotated[UploadFile, File()], commit: bool = False) -> dict[str, Any]:
            result = import_rows(db, ctx, resource, file, commit)
            if result["created"]:
                audit(db, ctx, f"{resource.key}.import", model.__tablename__, summary=f"Imported {result['created']} rows")
            return result

    if "update" in resource.actions:
        @router.patch(f"{prefix}/{{record_id}}", tags=tags, name=f"Change {resource.label.lower()}", dependencies=guard)
        def update_record(record_id: uuid.UUID, body: update_schema, db: Db, ctx: Member) -> dict[str, Any]:  # type: ignore[valid-type]
            values = _strip_sensitive(ctx, resource, body.model_dump(exclude_unset=True))  # type: ignore[attr-defined]
            table = model.__table__.columns
            if missing := [n for n, v in values.items() if v is None and not table[n].nullable]:
                raise invalid("Check the highlighted fields.", **dict.fromkeys(missing, "This is required."))
            obj = fetch(db, ctx, resource, record_id, lock=True)
            check_references(db, model, values)
            for name, value in values.items():
                setattr(obj, name, value)
            if resource.before_save:
                resource.before_save(db, ctx, obj, values)
            changed = changes_of(obj)
            db.flush()
            if resource.after_save:
                resource.after_save(db, ctx, obj, values)
            if changed:
                audit(db, ctx, f"{resource.key}.update", model.__tablename__, obj.id, changes=changed,
                      summary=f"Changed {', '.join(title_of(n).lower() for n in changed)}")
            return with_labels(db, model, [row_dict(obj, hidden_for(ctx, resource))])[0]

    if "delete" in resource.actions:
        @router.delete(f"{prefix}/{{record_id}}", tags=tags, status_code=204, name=f"Delete {resource.label.lower()}", dependencies=guard)
        def delete_record(record_id: uuid.UUID, db: Db, ctx: Member) -> None:
            obj = fetch(db, ctx, resource, record_id, lock=True)
            if resource.before_delete:
                resource.before_delete(db, ctx, obj)
            label = labels_for(db, model.__tablename__, [obj.id]).get(obj.id, "")
            if hasattr(obj, "deleted_at"):
                obj.deleted_at = dt.datetime.now(dt.UTC)
            else:
                db.delete(obj)
            db.flush()
            audit(db, ctx, f"{resource.key}.delete", model.__tablename__, record_id, summary=f"Deleted {label or resource.label.lower()}")

    return resource


def _strip_sensitive(ctx: Ctx, resource: Resource, values: dict[str, Any]) -> dict[str, Any]:
    if ctx.can("students.sensitive"):
        return values
    sensitive = {c.name for c in resource.model.__table__.columns if c.info.get("sensitive")}
    if any(values.get(name) for name in sensitive):
        raise forbidden("You can't change medical, category or disability details.")
    return {k: v for k, v in values.items() if k not in sensitive}
