# Clayox Backend

Flask REST API for Clayox ERP. Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Start

Needs Python 3.12+ and PostgreSQL 16+, with PostgreSQL running. On a Mac:
`brew install postgresql@16 redis`, then `brew services start postgresql@16` and
`brew services start redis`.

Redis counts requests for the rate limits. It is required in production and optional in
development. If it stops, the API keeps working and each server process counts by itself.
To use it, set `RATELIMIT_STORAGE_URI=redis://localhost:6379/0` in `.env`.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
./scripts/setup_local_db.sh
.venv/bin/flask db upgrade
.venv/bin/flask create-super-admin
.venv/bin/python run.py
```

- Health: http://localhost:5050/api/health/ready
- API documentation: http://localhost:5050/api/docs

The outbox worker runs as a second process: `.venv/bin/python worker.py`

## First steps

1. Sign in as the Super Admin: `POST /api/auth/login`. Send `"client": "mobile"` to get the
   refresh token in the reply; the web app gets it as a cookie.
2. Create a company, then its admin: `POST /api/companies/{id}/admins`. The reply contains a
   one-time `password_link` to pass on.
3. The link opens the web app. Without it, use the part after `#token=` with
   `POST /api/auth/reset-password`.

Send `X-Company-Id` to choose the company. People with only one company can leave it out.

Forgot-password emails are written to the worker's log in development. Real email arrives in
Phase 11; until then, an admin can create a new link with `POST /api/users/{id}/password-link`.

## Setting up approvals

A Company Admin does this once for each document type (`GET /api/documents/types`):

1. `POST /api/approvals/workflows` creates a draft with amount bands, levels and approvers.
2. `POST /api/approvals/workflows/{id}/preview` shows who would approve an example document.
3. `POST /api/approvals/workflows/{id}/activate` puts it into use.

Approvers need a role with the document's `view` and `approve` permissions. If nobody can
approve, the document waits and appears in `GET /api/approvals/instances?status=CONFIG_ERROR`.

## Buying

1. `POST /api/requisitions` saves a draft, `POST /api/requisitions/{id}/submit` sends it for approval.
2. After approval, `POST /api/purchase-orders/from-requisition` orders all or part of it.
3. The order has its own approval. Then `POST /api/purchase-orders/{id}/issue` fixes what the
   supplier has.

Before this works, a company needs its GSTIN, products, a CC code, a supplier with a GST state,
roles with the needed permissions, and an active workflow for each of the two document types.

## Test

```bash
.venv/bin/pytest
```

Tests use `clayox_test` only, and rebuild it on every run.

## Database changes

```bash
.venv/bin/flask db migrate -m "add companies"
.venv/bin/flask db upgrade
```

Read every generated migration before using it. The app connects as `clayox_app`, which
cannot change tables. Migrations connect as `clayox_owner`. For an append-only table, add
the `refuse_history_change()` trigger and revoke `UPDATE, DELETE` from the app role, as in
the first migration.

## Permissions

A new module declares its permissions in `permissions.py`, imports that file in
`register_permissions()`, and adds the same rows to the `permissions` table in a migration.
A new table with `company_id` needs a row-level security policy in its migration, as in
`0003_authorization`. Tests fail if either is missing.

## API contract

`docs/openapi.json` is the contract for the web and mobile apps. After changing an endpoint:

```bash
.venv/bin/flask openapi write --format=json docs/openapi.json
```

A test fails if the file is out of date.

## Production

- Set `APP_ENV=production`. The app refuses to start with missing or unsafe settings.
- Run `gunicorn run:app` and, separately, `python worker.py`.
- Back up `STORAGE_DIR` (attachments) together with the database.
- Set `ENCRYPTION_KEYS` and keep a copy apart from the database backup. Without it, supplier
  bank details cannot be read. `.env.example` shows how to make and change a key.
- Redis is required for rate limits (`RATELIMIT_STORAGE_URI`).
- Set `TRUSTED_PROXIES` to the number of proxies in front, so client IPs are correct.
- API documentation is turned off.

## Rules

- Models only in `app/models/`. Engines in `app/core/` never import `app/modules/`.
- Services own the transaction. Engine functions never commit.
- URLs are `/api/<module>/<feature>`.
- Success is `{"data": ...}`. Errors are `{"error": {"code", "message", "fields", "correlation_id"}}`.
