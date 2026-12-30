# Tenant isolation

A tenant is a school. Its records must never be visible to another school. Four layers enforce that, and each one works if the others fail.

## 1. The school comes from the session

No endpoint accepts a school id. `app/core/context.py` reads the session, finds the membership and takes the school from there. A `tenant_id` in a request body is refused, because request models forbid unknown fields.

Someone who belongs to two schools works in one at a time. Switching changes the session on the server.

## 2. The database refuses other schools' rows

160 of 169 tables belong to a school. Each has `tenant_id` and this policy:

```sql
USING (tenant_id = app_current_tenant()) WITH CHECK (tenant_id = app_current_tenant())
```

`app_current_tenant()` reads a setting that lasts for one transaction. `app/core/db.py` sets it when a transaction starts. If it isn't set, the answer is null and no row matches: a forgotten setting shows nothing, not everything.

| Role | Used by | Row-level security |
|---|---|---|
| `satrika_owner` | Migrations only | Owns the tables |
| `satrika_app` | Every request made for a school | Applies |
| `satrika_platform` | Sign-in, the platform console, background jobs | Bypassed. This code always names the school in its query. |

## 3. Rows can't point across schools

A foreign key from one school-owned table to another includes the school: `(tenant_id, student_id) → students (tenant_id, id)`. Even a bug that wrote the wrong id couldn't connect two schools.

## 4. Rights are narrow

`satrika_app` can't change or delete rows in `fee_ledger`, `receipts` or `audit_logs`. It can't read password hashes. It can't change a school's status or plan.

## Other places data could leak

| Place | How it is handled |
|---|---|
| Files | One private bucket. Keys start with the school's id. Files are served only by the API, after a permission check, through links that last five minutes and name the school. |
| Cache | Keys include the school or the session. |
| Jobs | Each message names its school. The worker opens a session for that school only. |
| Errors | A record in another school answers 404, exactly like one that doesn't exist. |
| Lookups and search | Run under the same policies as everything else. |
| Exports and PDFs | Same session, same policies. |

## How it is tested

`backend/tests/test_isolation.py` creates two schools and tries to cross between them: every register (list, read, change, delete, export), every workflow route, guessed ids, foreign ids inside request bodies, direct SQL as `satrika_app` with no school set, and a check that every table with `tenant_id` has a policy. A new school-owned table without one fails the build.

`e2e/tests/access.spec.ts` repeats the main cases through the browser.

## Adding a school-owned table

1. Inherit from `TenantEntity`. Use `fk("table")`, which includes the school in the key.
2. Create the migration, and call `app.core.rls.secure(op.get_bind())` at its end.
3. Run `tests/test_isolation.py`.
