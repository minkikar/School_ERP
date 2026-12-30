"""Writes the database and API references from the code itself: python -m app.describe schema | api"""

import sys
from collections import defaultdict
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql

from app.models import metadata

NOTE = "This file is written by `scripts/generate-docs`. Change the code, then run it again.\n"


def _references(table: Any) -> dict[str, str]:
    found = {}
    for constraint in table.constraints:
        if isinstance(constraint, ForeignKeyConstraint):
            pairs = [(c.parent.name, c.column.table.name) for c in constraint.elements if c.parent.name != "tenant_id"]
            found |= dict(pairs)
    return found


def schema() -> str:
    import importlib
    import inspect
    import pkgutil

    import app.modules
    from app.core.model import Entity

    groups: dict[str, list[Any]] = defaultdict(list)
    docs: dict[str, str] = {}
    for info in pkgutil.walk_packages(app.modules.__path__, "app.modules."):
        if not info.name.endswith(".models"):
            continue
        for _, model in inspect.getmembers(importlib.import_module(info.name), inspect.isclass):
            if issubclass(model, Entity) and model.__module__ == info.name and hasattr(model, "__table__"):
                groups[info.name.split(".")[2]].append(model.__table__)
                docs[model.__tablename__] = inspect.cleandoc(model.__doc__ or "") if model.__doc__ else ""
    owned = sum("tenant_id" in t.c for t in metadata.sorted_tables)
    out = ["# Database schema\n", NOTE, f"PostgreSQL 18. {len(metadata.sorted_tables)} tables, {owned} of them owned by one school.\n",
           "Rules that hold everywhere:\n", "- Primary keys are UUIDv7, so they sort by creation time and can't be guessed.",
           "- A table with `tenant_id` has row-level security. Its foreign keys to other school-owned tables include `tenant_id`, so a row can't point into another school.",
           "- Every table has `created_at` and `updated_at`. They are left out below, with `id` and `tenant_id`.", "- Money is stored in paise, as whole numbers, in columns ending in `_paise`.",
           "- `fee_ledger`, `receipts` and `audit_logs` can only be added to. The application's database role has no right to change or delete their rows.\n"]
    for module in sorted(groups):
        out.append(f"\n## {module.replace('_', ' ').capitalize()}\n")
        for table in sorted(groups[module], key=lambda t: t.name):
            links = _references(table)
            out.append(f"### {table.name}{'' if 'tenant_id' in table.c else ' (shared by the platform)'}\n")
            if docs.get(table.name):
                out.append(docs[table.name].split("\n\n")[0].replace("\n", " ") + "\n")
            out += ["| Column | Type | Notes |", "|---|---|---|"]
            for column in table.c:
                if column.name in ("id", "tenant_id", "created_at", "updated_at"):
                    continue
                notes = ([f"→ {links[column.name]}"] if column.name in links else []) + ([] if column.nullable else ["required"])
                out.append(f"| {column.name} | {column.type.compile(postgresql.dialect()).lower()} | {', '.join(notes)} |")
            unique = [", ".join(c.name for c in u.columns if c.name != "tenant_id") for u in table.constraints if isinstance(u, UniqueConstraint)]
            unique = [u for u in unique if u and u != "id"]
            checks = [str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint) and " IN " not in str(c.sqltext) and "= ANY" not in str(c.sqltext)]
            if unique:
                out.append(f"\nUnique{' within a school' if 'tenant_id' in table.c else ''}: " + "; ".join(sorted(unique)) + ".")
            if checks:
                out.append("\nChecked: " + "; ".join(f"`{c}`" for c in sorted(checks)) + ".")
            out.append("")
    return "\n".join(out)


def api() -> str:
    from app.main import app

    spec = app.openapi()
    groups: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            groups[(operation.get("tags") or ["Other"])[0]].append((path, method.upper(), (operation.get("description") or operation.get("summary") or "").split("\n")[0]))
    count = sum(len(v) for v in groups.values())
    out = ["# API reference\n", NOTE, f"{count} operations under `/api/v1`. While the stack is running, http://localhost:4301/docs shows every field and lets you try requests.\n",
           "## How to call it\n", "1. `POST /api/v1/auth/login` with `identifier` and `password`, and the header `X-Satrika-Client: web`. The answer holds `access_token`, valid for 15 minutes. A refresh cookie is set as well.",
           "2. Send `Authorization: Bearer <access_token>` with every request.", "3. When a request answers 401, `POST /api/v1/auth/refresh` with the same `X-Satrika-Client` header gives a new token.\n",
           "The school always comes from the session. There is no school id to send, and one sent by mistake is ignored or refused.\n",
           "Errors have one shape: `{\"error\": {\"code\", \"message\", \"fields\"}}`. `fields` names each input that needs attention. A record in another school answers 404, exactly like one that doesn't exist.\n",
           "Lists answer `{items, total, page, page_size, pages}` and take `q`, `sort` (add `-` for descending), `page` and `page_size`. Registers also have `/export?format=xlsx|csv` and, where rows can be created, `/import`, which checks the whole file and saves nothing unless `commit=true` and every row is right.\n"]
    for tag in sorted(groups):
        out += [f"\n## {tag}\n", "| | Path | |", "|---|---|---|"]
        out += [f"| {method} | `{path.removeprefix('/api/v1')}` | {text} |" for path, method, text in groups[tag]]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print({"schema": schema, "api": api}[sys.argv[1]]())
