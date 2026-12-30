# Architecture

Satrika is one backend, one web app, a worker and a scheduler, with PostgreSQL, Redis and object storage. Everything runs on one computer through Docker Compose.

```
browser ──► web :4300 ──/api──► api ──┬──► db        PostgreSQL 18, row-level security
           (Vite dev server,          ├──► redis     cache, rate limits, job queue
            proxies /api)             ├──► storage   SeaweedFS (S3), private bucket
                                      └──► mail      Mailpit, a local test inbox
           scheduler ──► redis ──► worker ──► db, storage, mail
```

The database, Redis and storage sit on an internal network with no published ports. The web app, API, test inbox and optional tools are published on `127.0.0.1` only.

## Why a modular monolith

A school's modules share almost everything: students, staff, dates, money. Enrolling a child creates a student, places them in a section and issues invoices. In one process with one database that is one transaction. Split into services it would be a distributed one, with more ways to go wrong and nothing gained at this size.

The modules are still separate in the code. Each folder under `backend/app/modules` has its own models, service and routes. A module calls another through its service functions, never by writing its tables. If one module ever needs its own service, that is the line to cut along.

## Backend

Python 3.13, FastAPI, Pydantic 2, SQLAlchemy 2.1 (synchronous), Alembic, psycopg 3.

| Part | What it does |
|---|---|
| `app/core/context.py` | Works out who is asking, for which school, and what they may do. `Db`, `Member`, `require("permission")`. |
| `app/core/db.py` | Two engines for two database roles. Sets the school for each transaction and stamps `tenant_id` on new rows. |
| `app/core/rls.py` | Row-level security and grants, applied by migrations. |
| `app/core/crud.py` | Registers: one declaration gives a list with search, filters, sorting, paging, create, update, delete, import and export, plus a description the web app draws its forms from. About 60 of them. |
| `app/core/audit.py`, `sequence.py`, `cache.py`, `export.py`, `storage.py` | Audit log, gap-free numbers, Redis, Excel, CSV and PDF, files. |
| `app/modules/*` | The product. |
| `app/integrations/*` | Messages and payments behind small interfaces. The local versions simulate. |
| `app/jobs.py`, `worker.py`, `scheduler.py` | Work outside a request. The scheduler only queues; the worker does the work. |

**Requests are synchronous.** FastAPI runs them in a thread pool. The work is database work, and plain code is easier to get right than async code with sessions.

**Rules live in services, not routes.** Demo data, imports and jobs use the same functions as the API, so they can't skip a check.

**Money** is whole paise in `bigint`. The fee ledger can only be added to. For any student, debits minus credits equals unpaid invoices minus unused credit, and a test checks it.

**Two people.** Refunds, concessions, expenses, payroll, mark sheets, attendance corrections and circulars need someone other than the person who started them. The service enforces it.

**Numbers** such as `R26-00042` come from one locked row for each school and kind, taken in the same transaction as the record, so there are no gaps and no duplicates.

**Messages** use an outbox. The notification and its deliveries are written in the same transaction as the event. The worker sends them and retries with growing waits.

## Web app

React 19, React Router, TanStack Query, React Hook Form, Zod, Tailwind 4, Vite, TypeScript.

- `src/lib`: API client, session, data hooks, formatting. `names.ts` is generated from the backend, so a misspelt permission or register fails the build.
- `src/ui`: the design system. See [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md).
- `src/app`: shell, navigation, brand.
- `src/staff`, `src/family`, `src/learn`, `src/console`, `src/site`: one folder for each portal and the public site. Each area is downloaded the first time someone opens it.

The access token lives only in memory. The refresh token is in a cookie that scripts can't read. The browser talks to one origin, so no CORS is needed.

## Background work

| When | What |
|---|---|
| As it happens | Send each message, once the event that caused it is saved |
| Every minute | Publish scheduled circulars, submit online tests whose time ran out |
| Every 5 minutes | Retry failed deliveries |
| 1:30 am | Late fees, reminders for fees, library books and homework, overdue complaints, unfinished payment orders, subscription renewals and grace periods, usage figures |
| On request | Report cards and ID cards for a whole section |

Every job can run twice without doing anything twice.

## Choices and what they cost

| Choice | Instead of | Because | Cost |
|---|---|---|---|
| Shared tables with row-level security | A schema or database for each school | One migration, simple cross-school billing, strong isolation inside the database | A noisy school shares hardware with others |
| SeaweedFS for files | MinIO | MinIO's community edition is archived with open vulnerabilities | Less familiar |
| Dramatiq | Celery | Smaller, safe defaults, enough for this work | Smaller community |
| Synchronous SQLAlchemy | Async | Simpler code and sessions | Threads limit very high concurrency. More API processes solve that. |
| No SQLAlchemy relationships | Mapped relationships | Every query is visible, so no hidden N+1 and no lazy load outside a session | More explicit joins |
| Registers described by the backend | A hand-written page for each list | About 60 lists behave the same and stay in step | Unusual screens still need their own page |
