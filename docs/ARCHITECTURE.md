# Clayox ERP: Architecture

Status: **approved on 2026-12-27**, with the default answers in Section 18. Phases 2 to 10 are complete, except that the iPhone app has not been built or tested yet.
Scope: multi-company ERP. First domain is Procurement (Requisition → Approval → Purchase Order).

Contents: [1 Decisions](#1-key-decisions) · [2 Directories](#2-three-independent-directories) · [3 Backend modules](#3-backend-module-architecture) · [4 API map](#4-api-ownership-and-endpoints) · [5 ER diagram](#5-database-er-diagram) · [6 Document Engine](#6-document-engine) · [7 Approval Engine](#7-approval-engine) · [8 RBAC](#8-rbac) · [9 Isolation](#9-company-and-project-isolation) · [10 Requisition to PO](#10-requisition-to-po) · [11 Full lifecycle example](#11-full-lifecycle-example) · [12 Adding a module](#12-adding-a-future-module) · [13 Web](#13-web-architecture) · [14 Mobile](#14-mobile-architecture) · [15 Notifications](#15-notifications-and-outbox) · [16 Security](#16-security) · [17 Roadmap](#17-roadmap) · [18 Agreed answers](#18-agreed-answers)

---

## 1. Key decisions

| # | Decision | Why |
|---|---|---|
| D1 | Three separate roots: `clayox_backend`, `clayox_frontend`, `clayox_mobile`. Each has its own git repo, dependencies, env and deployment. | Your rule. The old `erp_backend` and `erp-frontend` are not touched or reused. |
| D2 | URLs are `/api/<module>/<feature>`, with no version part. | Your rule. Without versions, a released mobile app can break if an API changes, so changes must only **add** fields. Mobile sends `X-App-Version`, and the API can answer "please update" (426). |
| D3 | `documents.id` is also the primary key of `requisitions` and `purchase_orders`. | One ID everywhere. No mapping between "document ID" and "requisition ID". |
| D4 | Status is stored **only** in `documents.status`. | Two copies of a status will eventually disagree. |
| D5 | Engines never import business modules. Modules register with the engines. | Finance, HR and Inventory can be added without changing the engines. Checked automatically in CI. |
| D6 | A started approval keeps a frozen copy of its workflow. | An admin editing a workflow must not change approvals already running. |
| D7 | Amount bands mean `min < amount ≤ max`. | With "0–10,000" and "10,001–50,000", a requisition of ₹10,000.50 matches nothing. |
| D8 | Notifications go through a database outbox and a small worker process. | A WhatsApp or email failure can never block or undo an approval. No message broker needed. |
| D9 | The server returns `available_actions` with each document. | Web and mobile show the right buttons without holding any business rules. |
| D10 | Money is `NUMERIC`, sent as a string in JSON, and calculated only in the backend. | Avoids floating point errors. |

**Backend stack:** Flask, flask-smorest (validation + OpenAPI), SQLAlchemy 2, Alembic, PostgreSQL, pytest. Redis is needed only in production, for rate limits shared between server processes. If it stops, the API keeps working and each process counts by itself.

```mermaid
flowchart TB
  WEB["clayox_frontend<br/>Next.js"] -->|HTTPS JSON| API
  MOB["clayox_mobile<br/>Flutter"] -->|HTTPS JSON| API
  subgraph BE["clayox_backend"]
    API["Auth, tenant context, rate limit"] --> MODS
    API --> ENG
    MODS["Business modules<br/>requisitions, purchase_orders, suppliers ..."] --> ENG
    ENG["Core engines<br/>document, approval, authorization,<br/>numbering, files, audit, events"]
    WORKER["Outbox worker"]
  end
  MODS --> DB[("PostgreSQL")]
  ENG --> DB
  WORKER --> DB
  ENG --> FILES[("File storage")]
  WORKER --> CH["In-app, email,<br/>WhatsApp, push"]
```

---

## 2. Three independent directories

```text
PycharmProjects/
├── clayox_backend/
├── clayox_frontend/
└── clayox_mobile/
```

### 2.1 clayox_backend

```text
clayox_backend/
├── app/
│   ├── __init__.py              # create_app()
│   ├── config/  extensions/  middleware/  common/  utils/
│   ├── models/                  # ALL SQLAlchemy models, nowhere else
│   │   ├── user.py  company.py  project.py  department.py*
│   │   ├── membership.py  role.py  permission.py  user_session.py*
│   │   ├── document.py  document_revision.py  document_event.py  attachment.py
│   │   ├── approval_workflow.py  approval_level.py  approval_instance.py
│   │   ├── approval_task.py  approval_history.py  approval_delegation.py*
│   │   ├── requisition.py  requisition_item.py
│   │   ├── purchase_order.py  purchase_order_item.py  requisition_allocation.py*
│   │   ├── supplier.py  product.py (with categories* and units*)  cost_centre.py
│   │   └── notification.py  audit_log.py  outbox_event.py*
│   │       number_sequence.py*  idempotency_key.py*
│   ├── core/
│   │   ├── authentication/  authorization/  tenant_management/
│   │   ├── document_engine/     # registry, service, state_machine, routes
│   │   ├── approval_engine/     # selector, resolver, engine, routes
│   │   ├── event_engine/        # outbox writer + worker
│   │   └── notification_engine/  audit_engine/  file_management/  numbering_engine/
│   └── modules/
│       ├── auth/  users/  companies/  projects/  departments*/  roles_permissions/
│       ├── procurement/  requisitions/  purchase_orders/
│       ├── suppliers/  products/  cost_centres/
│       └── notifications/  reports/  whatsapp/
├── migrations/
├── tests/                       # unit, integration, authorization,
│                                # approval_engine, document_engine
├── docs/  requirements.txt  .env.example  run.py  worker.py  README.md
```

`*` = added to your list because the design needs it (for example, "Department Head" approval needs departments).

### 2.2 clayox_frontend

```text
clayox_frontend/
├── src/
│   ├── app/                     # routes only, thin pages
│   ├── components/              # shared UI
│   ├── modules/                 # authentication, dashboard, companies, projects,
│   │   └── requisitions/        # users, procurement, requisitions, approvals,
│   │       ├── api.ts           # purchase_orders, suppliers, products,
│   │       ├── hooks.ts         # document_history, settings
│   │       ├── schemas.ts
│   │       └── components/
│   ├── services/  hooks/  contexts/  lib/  types/  utils/
├── public/  package.json  .env.example  README.md
```

### 2.3 clayox_mobile

```text
clayox_mobile/
├── lib/
│   ├── core/                    # network, authentication, permissions,
│   │                            # storage, routing, widgets
│   ├── modules/                 # authentication, dashboard, procurement,
│   │   └── requisitions/        # requisitions, approvals, purchase_orders,
│   │       ├── data/            # document_history, notifications, profile
│   │       ├── providers/
│   │       └── screens/
│   └── main.dart
├── test/  pubspec.yaml  README.md
```

---

## 3. Backend module architecture

Every module has the same files, each with one job:

| File | Job | Must not |
|---|---|---|
| `routes.py` | HTTP in and out, permission decorators | contain business rules |
| `schemas.py` | Validate input, shape output | touch the database |
| `service.py` | Business rules; owns the transaction | build HTTP responses |
| `repository.py` | Queries, always filtered by company | commit |
| `permissions.py` | Declares the module's permissions | |
| `events.py` | Registers document type and hooks | |
| `constants.py`, `tests/` | Constants, module tests | |

**Dependency map** (arrows mean "may import"):

```mermaid
flowchart LR
  PO[purchase_orders] --> REQ[requisitions]
  PO --> SUP[suppliers]
  PO --> PROD[products]
  REQ --> PROD
  REQ --> CC[cost_centres]
  PROC["procurement<br/>dashboard only"] --> REQ
  PROC --> PO
  REQ --> CORE[core engines]
  PO --> CORE
  SUP --> CORE
  PROD --> CORE
  CC --> CORE
  CORE --> MODELS[models]
```

- A module calls another module only through its `service.py`, never its repository.
- `core` importing from `modules` fails the CI build.

**How a business module talks to the engines** (submitting a requisition):

```mermaid
sequenceDiagram
  actor U as User
  participant R as requisitions.service
  participant D as Document Engine
  participant A as Approval Engine
  participant DB as PostgreSQL
  U->>R: POST /api/requisitions/{id}/submit
  R->>DB: BEGIN
  R->>D: lock(document, row_version)
  R->>R: check items, CC code, totals
  R->>A: submit(document, row_version)
  A->>D: transition(SUBMITTED)
  A->>A: select workflow, resolve approvers
  A->>DB: instance, levels, tasks
  A->>D: transition(PENDING_APPROVAL)
  D->>DB: status, events, outbox rows
  R->>DB: COMMIT
  R-->>U: document + available_actions
```

The requisition module never sees levels or approvers. It says "submit" and later receives `on_approved`, `on_rejected` or `on_returned`.

---

## 4. API ownership and endpoints

Pattern: `/api/<module>/<feature>`. Multi-word names use hyphens.

| Prefix | Owner | Endpoints |
|---|---|---|
| `/api/auth` | auth | `POST login, refresh, logout, logout-all, forgot-password, reset-password, change-password` · `GET me, sessions` · `DELETE sessions/{id}` |
| `/api/users` | users | `GET, POST /` · `GET, PUT /{id}` · `POST /{id}/activate, deactivate, password-link` · `POST /{id}/lock, unlock` (Super Admin) · `GET, PUT /{id}/assignments` |
| `/api/companies` | companies | `GET, POST /` · `GET, PUT /{id}` · `POST /{id}/activate, deactivate` · `GET, POST /{id}/admins` · `DELETE /{id}/admins/{user_id}` · `GET, PUT /{id}/settings` |
| `/api/projects` | projects | `GET, POST /` · `GET, PUT /{id}` · `POST /{id}/activate, deactivate` · `GET, POST /{id}/members` · `DELETE /{id}/members/{user_id}` · `GET /{id}/available-members` |
| `/api/departments` | departments | `GET, POST /` · `GET, PUT /{id}` |
| `/api/roles` | roles_permissions | `GET, POST /` · `GET, PUT, DELETE /{id}` · `PUT /{id}/permissions` |
| `/api/permissions` | roles_permissions | `GET /` · `GET /mine` |
| `/api/cost-centres`, `/api/products`, `/api/suppliers` | each module | `GET, POST /` · `GET, PUT /{id}` · `POST /{id}/activate, deactivate` · suppliers also `GET, PUT /{id}/bank-details` |
| `/api/products/categories`, `/api/products/units` | products | `GET, POST /` · `PUT /{id}` |
| `/api/requisitions` | requisitions | `GET, POST /` · `GET, PUT /{id}` · `POST /{id}/submit, resubmit, cancel` · `GET /{id}/convertible-items` |
| `/api/purchase-orders` | purchase_orders | `GET /, suppliers` (to choose one) · `GET, PUT /{id}` · `POST /from-requisition` · `POST /{id}/submit, resubmit, revise, issue, cancel` |
| `/api/procurement` | procurement | `GET dashboard, traceability/{document_id}` |
| `/api/documents` | Document Engine | `GET /, types` · `GET /{id}` · `GET /{id}/history, revisions, revisions/{no}, events` · `GET, POST /{id}/attachments` · `GET, DELETE /{id}/attachments/{attachment_id}` |
| `/api/approvals` | Approval Engine | see below |
| `/api/notifications` | notifications | `GET /` · `GET unread-count` · `POST /{id}/read, read-all` · `GET, PUT preferences` |
| `/api/reports` | reports | `GET requisitions, purchase-orders, approval-ageing, audit-logs` |
| `/api/whatsapp` | whatsapp | `GET, POST webhook` · `GET, PUT settings` |

**Approval APIs**

```text
GET   /api/approvals/inbox
GET   /api/approvals/history?document_id=
GET   /api/approvals/tasks              GET /api/approvals/tasks/{id}
POST  /api/approvals/tasks/{id}/approve | reject | return | clarification
POST  /api/approvals/tasks/{id}/clarification-reply | delegate | reassign
GET   /api/approvals/tasks/{id}/candidates        # who can take a task over
GET   /api/approvals/instances/{id}/candidates    # who can stand in at a blocked level
GET   /api/approvals/colleagues         GET /api/approvals/roles      # names to choose from
GET   /api/approvals/workflows          POST /api/approvals/workflows
GET   /api/approvals/workflows/{id}     PUT  /api/approvals/workflows/{id}
DELETE /api/approvals/workflows/{id}              # drafts only
POST  /api/approvals/workflows/{id}/activate | deactivate | preview
GET   /api/approvals/instances?status=            # CONFIG_ERROR: nobody can approve
POST  /api/approvals/instances/{id}/retry         # after fixing a configuration error
GET   /api/approvals/delegations        POST /api/approvals/delegations
DELETE /api/approvals/delegations/{id}            # end it early
```

`preview` lets an admin enter a project and amount and see exactly who would approve, before activating.

Task routes need no `X-Company-Id`: the company comes from the task, because the inbox covers all of a person's companies. `tasks?document_id=` gives the buttons for a document page.

**Contract rules for all modules**

- Success: `{"data": ..., "meta": {"page", "page_size", "total"}}`. Error: `{"error": {"code", "message", "fields", "correlation_id"}}`.
- `fields` always has one shape: `{"email": ["..."], "items.0.quantity": ["..."]}`.
- The code `CONFLICT` only means "someone else changed this first, reload". Every other conflict has its own code.
- `PUT /{id}` is the only way to save changes.
- Saves send the `row_version` they loaded. If someone else saved first, the answer is `409`.
- A double tap runs once. Approval decisions can simply be sent again: the same person's same decision gets the same answer. Submitting twice is stopped by `row_version`. Creating a requisition or a PO accepts an `Idempotency-Key` header: a random text that the app makes and sends again when it retries. It is remembered for 7 days.
- `status`, `total`, `company_id` and `created_by` in a request body are refused with `422`.
- Lists are paged and filtered in SQL.

---

## 5. Database ER diagram

Every business table also has `company_id`, `created_at` and `updated_at`. Only the important columns are shown.

### 5.1 Identity and access

```mermaid
erDiagram
  COMPANIES ||--o{ PROJECTS : has
  COMPANIES ||--o{ DEPARTMENTS : has
  COMPANIES ||--o{ ROLES : defines
  COMPANIES ||--o{ COMPANY_MEMBERSHIPS : has
  USERS ||--o{ COMPANY_MEMBERSHIPS : joins
  USERS ||--o{ USER_SESSIONS : opens
  USERS ||--o{ PASSWORD_TOKENS : "chooses password with"
  COMPANY_MEMBERSHIPS ||--o{ PROJECT_MEMBERSHIPS : "assigned by"
  PROJECTS ||--o{ PROJECT_MEMBERSHIPS : has
  COMPANY_MEMBERSHIPS ||--o{ ROLE_ASSIGNMENTS : holds
  COMPANY_MEMBERSHIPS }o--o| DEPARTMENTS : "works in"
  PROJECTS |o--o{ ROLE_ASSIGNMENTS : "scopes, null = company"
  ROLES ||--o{ ROLE_ASSIGNMENTS : given
  ROLES ||--o{ ROLE_PERMISSIONS : contains
  PERMISSIONS ||--o{ ROLE_PERMISSIONS : in
  USERS {
    uuid id PK
    string email UK
    string password_hash
    bool is_super_admin
    bool is_active
  }
  COMPANY_MEMBERSHIPS {
    uuid id PK
    uuid user_id FK
    uuid company_id FK
    uuid department_id FK
    uuid reports_to_id FK
    bool is_company_admin
    bool is_active
  }
  ROLE_ASSIGNMENTS {
    uuid id PK
    uuid membership_id FK
    uuid role_id FK
    uuid project_id FK
  }
  DEPARTMENTS {
    uuid id PK
    string name
    uuid head_membership_id FK
  }
  PERMISSIONS {
    uuid id PK
    string module
    string action
  }
```

### 5.2 Documents

```mermaid
erDiagram
  DOCUMENTS ||--|{ DOCUMENT_REVISIONS : versions
  DOCUMENTS ||--|{ DOCUMENT_EVENTS : timeline
  DOCUMENTS ||--o{ ATTACHMENTS : has
  DOCUMENTS ||--o{ APPROVAL_INSTANCES : "approved through"
  DOCUMENTS ||--o| REQUISITIONS : "same id"
  DOCUMENTS ||--o| PURCHASE_ORDERS : "same id"
  DOCUMENTS {
    uuid id PK
    string doc_type
    string doc_number UK
    uuid company_id FK
    uuid project_id FK
    uuid department_id FK
    string module
    string title
    string status
    int current_revision
    decimal amount
    string currency
    uuid created_by FK
    int row_version
  }
  DOCUMENT_REVISIONS {
    uuid id PK
    uuid document_id FK
    int revision_no
    jsonb snapshot
    jsonb changes
    uuid created_by FK
  }
  DOCUMENT_EVENTS {
    bigint id PK
    uuid document_id FK
    string doc_type
    int revision_no
    string event_type
    uuid actor_id FK
    uuid company_id FK
    uuid project_id FK
    string previous_status
    string new_status
    string remarks
    uuid correlation_id
    jsonb metadata
    timestamp occurred_at
  }
```

### 5.3 Approvals

```mermaid
erDiagram
  APPROVAL_WORKFLOWS ||--|{ APPROVAL_WORKFLOW_RULES : "amount bands"
  APPROVAL_WORKFLOW_RULES ||--|{ APPROVAL_LEVELS : steps
  APPROVAL_LEVELS ||--|{ APPROVAL_LEVEL_ASSIGNEES : slots
  APPROVAL_WORKFLOWS |o--o{ APPROVAL_INSTANCES : used_by
  APPROVAL_INSTANCES ||--|{ APPROVAL_INSTANCE_LEVELS : progress
  APPROVAL_INSTANCE_LEVELS ||--o{ APPROVAL_TASKS : assigns
  APPROVAL_INSTANCES ||--o{ APPROVAL_HISTORY : records
  APPROVAL_DELEGATIONS |o--o{ APPROVAL_TASKS : creates
  APPROVAL_WORKFLOWS {
    uuid id PK
    uuid family_id
    string doc_type
    uuid company_id FK
    uuid project_id FK
    uuid department_id FK
    int version
    string status
    date effective_from
    date effective_to
    string minor_change_policy
  }
  APPROVAL_WORKFLOW_RULES {
    uuid id PK
    decimal min_amount
    decimal max_amount
  }
  APPROVAL_LEVELS {
    uuid id PK
    int level_no
    string completion "ALL ANY MIN_N"
    int min_approvals
    bool remarks_required
    bool allow_delegation
    int sla_hours
  }
  APPROVAL_LEVEL_ASSIGNEES {
    uuid id PK
    string resolver_type
    uuid role_id FK
    uuid membership_id FK
    string holder_rule "ANY EVERY"
  }
  APPROVAL_INSTANCES {
    uuid id PK
    uuid document_id FK
    int revision_no
    int cycle_no
    jsonb workflow_snapshot
    string status
    int current_level
    jsonb problems
  }
  APPROVAL_TASKS {
    uuid id PK
    uuid assignee_id FK
    uuid on_behalf_of_id FK
    intarray units
    string status
    timestamp due_at
    timestamp acted_at
  }
  APPROVAL_HISTORY {
    bigint id PK
    uuid task_id FK
    int level_no
    string action
    uuid actor_id FK
    uuid on_behalf_of_id FK
    string remarks
    timestamp acted_at
  }
```

`approval_instance_levels` is an addition to your list. It stores the live state of each level, so progress does not have to be worked out from tasks every time.

### 5.4 Procurement

```mermaid
erDiagram
  REQUISITIONS ||--|{ REQUISITION_ITEMS : has
  PURCHASE_ORDERS ||--|{ PURCHASE_ORDER_ITEMS : has
  REQUISITION_ITEMS ||--o{ REQUISITION_ALLOCATIONS : "converted by"
  PURCHASE_ORDER_ITEMS ||--o{ REQUISITION_ALLOCATIONS : "comes from"
  SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
  PRODUCTS ||--o{ REQUISITION_ITEMS : requested
  PRODUCTS ||--o{ PURCHASE_ORDER_ITEMS : ordered
  CATEGORIES ||--o{ PRODUCTS : groups
  UNITS ||--o{ PRODUCTS : measures
  COST_CENTRES ||--o{ REQUISITIONS : charged
  REQUISITIONS {
    uuid id PK "also FK to documents"
    date requisition_date
    date required_date
    uuid cost_centre_id FK
    string priority
    string purpose
  }
  REQUISITION_ITEMS {
    uuid id PK
    uuid product_id FK
    string specification
    decimal quantity
    uuid unit_id FK
    decimal est_unit_price
    decimal tax_rate
    decimal subtotal
    decimal total
  }
  PURCHASE_ORDERS {
    uuid id PK "also FK to documents"
    uuid supplier_id FK
    string supplier_state
    string place_of_supply
    string payment_terms
    string delivery_terms
    date expected_delivery
    int issued_revision_no
  }
  PURCHASE_ORDER_ITEMS {
    uuid id PK
    uuid product_id FK
    decimal quantity
    decimal unit_price
    decimal issued_quantity
    decimal discount
    decimal gst_rate
    decimal cgst
    decimal sgst
    decimal igst
    decimal total
  }
  REQUISITION_ALLOCATIONS {
    uuid id PK
    uuid requisition_item_id FK
    uuid po_item_id FK
    decimal quantity
    string status "ACTIVE RELEASED"
  }
```

Support tables: `notifications`, `notification_deliveries`, `outbox_events`, `audit_logs`, `number_sequences`, `idempotency_keys`.

**Master data** (Phase 7). All of it belongs to one company. Codes cannot change, and nothing is deleted, only deactivated.

| Table | Fields | Who can see it |
|---|---|---|
| `cost_centres` | code, name, description, project (empty = every project), budget | Members: active ones they can use, without budgets. `view`: everything |
| `product_categories`, `units` | name; units also a code | Every member |
| `products` | code, name, category, unit, HSN/SAC, GST %, description, specifications | Every member, because anyone may need to request one |
| `suppliers` | code, name, GSTIN, PAN, GST state, address, contact, payment terms, bank details | `suppliers.view`. Full bank details only with `suppliers.configure` |

- A CC code can be used only in its own project, or in every project if it has none. Documents check this through `cost_centres.service.require_usable()`.
- The GST state comes from the GSTIN. The same GSTIN cannot be entered twice in one company.
- Bank account numbers are encrypted with `ENCRYPTION_KEYS`. Every view and change is in the audit log, with the last 4 digits only.

### 5.5 Constraints that protect the data

- Unique: `(company_id, doc_type, doc_number)`, `(document_id, revision_no)`, `(document_id, cycle_no)`, `(company_id, code)` on master data.
- Partial unique index: only one open approval instance per document.
- Composite foreign keys such as `(company_id, project_id) → projects(company_id, id)`. The database itself refuses to join Company A's document to Company B's project.
- Checks: quantity > 0, price ≥ 0, `max_amount > min_amount`.
- Triggers refuse `UPDATE` and `DELETE` on `document_events`, `document_revisions`, `approval_history` and `audit_logs`.
- Every foreign key used for filtering or joining is indexed, plus `(assignee_id, status)` on tasks for the inbox.

---

## 6. Document Engine

**It owns:** identity, number, status, revisions, events, attachments.
**It does not own:** items, suppliers, prices, or any business field.

### 6.1 Service interface

```python
documents.create(tenant, doc_type, project_id, build)     # number + revision 1 + event
documents.lock(tenant, document_id, doc_type)             # start of every change
documents.save(tenant, document, row_version, apply)      # new revision + diff + event
documents.transition(tenant, document, status, remarks=)  # the ONLY way to change status
documents.record_event(tenant, document, event_type, details=)
documents.available_actions(tenant, document)

approvals.submit(tenant, document, row_version)           # SUBMITTED, then finds the approvers
```

`build` and `apply` are the module's own functions that write its rows, such as items. None of these commit. The calling service owns one transaction, so a failure anywhere undoes everything.

### 6.2 Revisions

- Each save writes a full JSON snapshot, plus a list of changes such as `items[1].quantity: 80 → 100`.
- Saving with nothing changed records a `DRAFT_SAVED` event but no new revision.
- Old revisions are never edited. Sensitive fields (such as bank details) are masked before the snapshot is stored, with a short keyed code so that a change is still noticed.
- Apps save when the user presses Save. There is no server autosave, so the history stays readable.

### 6.3 Status lifecycle

```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> SUBMITTED : submit
  SUBMITTED --> PENDING_APPROVAL : approvers found
  PENDING_APPROVAL --> PARTIALLY_APPROVED : a level completes, more remain
  PENDING_APPROVAL --> APPROVED : only level completes
  PARTIALLY_APPROVED --> APPROVED : last level completes
  PENDING_APPROVAL --> RETURNED : return
  PARTIALLY_APPROVED --> RETURNED : return
  RETURNED --> SUBMITTED : resubmit
  PENDING_APPROVAL --> REJECTED : reject
  PARTIALLY_APPROVED --> REJECTED : reject
  DRAFT --> CANCELLED : cancel
  RETURNED --> CANCELLED : cancel
  SUBMITTED --> CANCELLED : cancel
  PENDING_APPROVAL --> CANCELLED : cancel
  PARTIALLY_APPROVED --> CANCELLED : cancel
  APPROVED --> CANCELLED : cancel, if nothing converted
  REJECTED --> [*]
  CANCELLED --> [*]
```

- A document stays at `SUBMITTED` only when no valid workflow or approver was found (see 7.4).
- Content can be edited only in `DRAFT` and `RETURNED`.
- Each type adds its own states: Requisition adds `PARTIALLY_CONVERTED` and `FULLY_CONVERTED`. Purchase Order adds `ISSUED` and `REVISING`.

### 6.4 Events

All the event types in your spec are supported. Each event stores the actor, revision, old and new status, remarks, time and a `correlation_id` that links everything done by one request. Events are append-only.

`/history` is the readable timeline (events + approval history). `/events` is the raw log.

### 6.5 Document numbers

`number_sequences` holds one counter per company, project, document type and financial year. The row is locked while a number is taken, so two users can never get the same number. The format is a company setting, for example `REQ/{PROJECT}/{FY}/{SEQ}` → `REQ/KOL01/26-27/0001`. Numbers of cancelled documents are not reused. A company can reorder the four parts, but all four are needed to keep numbers unique.

### 6.6 Attachments

- Files can be added or removed only while the document is editable, so approvers always see the final set.
- Allowed: pdf, png, jpg, docx, xlsx, csv, txt. The content is checked, and Office files with macros are refused. There is no virus scan yet (Phase 12).
- Removing hides a file; it stays in storage for the history.
- Files are stored in `STORAGE_DIR` under random names and must be backed up with the database.

---

## 7. Approval Engine

It knows only: document ID, type, company, project, department, amount, requester. It never knows what a requisition is.

### 7.1 Configuration

```text
Workflow   (document type + company + optional project / department + dates)
 └─ Rule   (amount band)
     └─ Level 1..n        (completion: ALL, ANY or MIN_N)
         └─ Slot 1..n     (who: role, user, department head ...)
```

- **Sequential** = several levels. **Parallel** = several slots in one level.
- One role can have several holders. If two people are Finance Managers, a slot is filled by **any one** of them by default, or by **every** holder if configured.
- Activation is refused if amount bands overlap, leave a gap, or do not cover all amounts.
- Editing an active workflow creates a draft of the next version. The current one works until the draft is activated. If the new version starts on a later date, the current one ends the day before.
- Running approvals continue on their frozen copy.
- With `MIN_N`, one person counts once, even if they fit several slots. With `ALL`, one decision covers every slot the person fills.

### 7.2 Choosing the workflow

1. Active workflows for this company and document type, with today inside the effective dates.
2. The most specific wins: project + department → project → department → whole company.
3. Inside it, the band where `min < amount ≤ max` (a zero amount uses the first band).

Two equally specific active workflows cannot exist, because activation blocks it.

### 7.3 Finding the approvers

| Slot type | Who it finds |
|---|---|
| `ROLE_IN_PROJECT` | People with this role in **this document's project** (e.g. Project Manager) |
| `ROLE_IN_COMPANY` | People with this role at company level (e.g. Finance) |
| `USER` | One named person |
| `DEPARTMENT_HEAD` | Head of the document's department |
| `REPORTING_MANAGER` | The requester's manager |

Then, for each person found:

1. Remove inactive users and anyone without the `view` and `approve` permissions in this project.
2. Remove the requester: both the person who created the document and the one who submitted it (see Section 18).
3. If they have an active delegation, give the task to the delegate and record "on behalf of". The approver keeps it if the delegate may not approve this document, or is already an approver at this level.

Delegations apply to levels that start while they are active. People can only set up their own.

Approvers are resolved when a level **starts**, so a changed Project Manager is picked up. All levels are also checked at submission, to find setup problems early.

### 7.4 No approver found

The instance becomes `CONFIG_ERROR`, the document does not move forward, and Company Admins are notified with the exact level and reason. After fixing the setup they press Retry. **A level is never skipped.**

If this happens after the approval has begun, the approvals already given are kept. The admin can then also name a person for the empty place, with a reason. That person must have the right to approve and must not be the requester.

The notification itself arrives with Phase 11. Until then, `GET /api/approvals/instances?status=CONFIG_ERROR` lists these documents.

### 7.5 One approval, step by step

```mermaid
sequenceDiagram
  actor P as Approver
  participant A as Approval Engine
  participant D as Document Engine
  participant M as Module hook
  participant DB as PostgreSQL
  P->>A: approve(task, revision_no, remarks)
  A->>DB: BEGIN, lock document, instance, task
  A->>A: run all checks
  A->>DB: task APPROVED + history row
  alt level not complete
    A->>D: record_event(DOCUMENT_APPROVED)
  else level complete, more levels
    A->>DB: close other tasks, start next level
    A->>D: transition(PARTIALLY_APPROVED)
  else last level complete
    A->>D: transition(APPROVED)
    A->>M: on_approved(document)
  end
  A->>DB: outbox rows, COMMIT
```

**Checks before any decision:** task is pending · caller is its assignee · caller is not the requester · caller still has permission and access to this company and project · level is the current one · document is waiting for approval · the `revision_no` the approver saw is the current one.

Locks are always taken in the same order (document → instance → task). If two approvers click together, the second waits, then sees the new state and gets a clear `409`. There is no double approval. If the module's own hook fails, the decision is not saved either.

However a document is cancelled, its open approval closes in the same transaction.

### 7.6 Decisions

| Action | Effect | Remarks |
|---|---|---|
| Approve | Fills the slot; may complete the level | If configured |
| Reject | Approval stops, document `REJECTED`, final | Required |
| Return | Approval closes, document `RETURNED` and editable | Required |
| Request clarification | Task waits for the requester's reply; document stays locked. The approver can still reject or return. | Required |
| Delegate | Moves the task to someone who is not yet an approver at this level, if the level allows it | Required |
| Reassign | Admin only, e.g. for someone who left | Required |

### 7.7 After a return

Resubmitting always starts a **new cycle** and selects the workflow again, because the amount may now be in another band.

- **Significant change** (quantity, price, tax, product, supplier, CC code; declared by each document type): all earlier approvals are void and approval starts from Level 1.
- **Minor change** (such as remarks): follows the workflow's policy. `RESTART` is the default. `CARRY_FORWARD` keeps completed levels and records that they were carried forward.

Approval also starts from Level 1 if a file was added or removed, the amount or department changed, or the workflow was replaced. A type that declares no significant fields treats every change as significant.

Escalation: tasks have `due_at` from the start. The worker can later send reminders or escalate without a table change.

---

## 8. RBAC

```text
User → Company membership → Role assignment (whole company, or one project) → Role → Permissions
```

- A permission is `module + action`, e.g. `requisitions.create`. Actions: view, create, edit, delete, submit, approve, reject, return, cancel, export, configure.
- A user's rights in a project = company-wide roles + roles in that project. There are no "deny" rules, so results stay predictable.
- Each module declares its permissions in `permissions.py`. **Administrative** modules (users, projects, master data) are always open to Company Admins. **Business** modules (requisitions, purchase orders) are not: an admin needs a role there like everyone else.
- Company-level modules, such as users, count only when the role is given for the whole company.
- A project role needs membership of that project, and ends when the membership ends.
- Only Company Admins manage roles. Otherwise a role could be used to gain more rights.
- Example: *Site Engineer* in Project A and *Viewer* in Project B gives create in A and view only in B, with one user account.

| | Super Admin | Company Admin | User |
|---|---|---|---|
| Companies, Company Admins | Yes | No | No |
| Running approvals (see, retry, reassign) | Yes | Yes, own company, without title and amount unless they may read the document | By permission |
| Projects | Yes | Settings and members | No |
| Users | Yes, all companies | Yes, own company | By permission |
| Roles, master data, workflows | View | Yes, own company | By permission |
| Business documents | View | By role | By role |
| Approve | **Only if given a task** | **Only if given a task** | Only if given a task |

```python
@blp.post("/<uuid:requisition_id>/submit")
@require_auth
@require_permission("requisitions", "submit")   # checked in the document's own project
def submit_requisition(requisition_id): ...
```

`require_permission` proves the right exists in some project. The service then calls `check_project` (one record) or `limit_to_projects` (lists). If a route forgets, the request fails instead of returning data.

- The project is read from the **stored document**, never from the request.
- A test walks through every route and fails if one has no permission rule and is not on a short public list.
- An admin cannot give a role with permissions outside their own company.

### Accounts shared by companies

A person has one account, even in several companies. That creates a risk: one company's admin could reset the password and enter another company. So:

- Only a Super Admin can add an email that already has an account to another company.
- A Company Admin can change the name, phone or password link only of accounts used by their company alone, and never those of another Company Admin.
- Deactivating a user ends access to one company. Locking (Super Admin) ends it everywhere.
- Admins never see or choose passwords. New users get a one-time link that lasts 72 hours.

---

## 9. Company and project isolation

| Layer | What it does |
|---|---|
| 1. Request context | Loads the user's memberships. `X-Company-Id` is only a selection and is checked against them. The project comes from the record. |
| 2. Repository | Every query needs the context and adds the company and project filters. |
| 3. Foreign keys | Composite keys refuse links between companies. |
| 4. PostgreSQL row-level security | If a developer forgets a filter, the database still returns no foreign rows. A request with no company sees nothing. A test fails if a new table with `company_id` is not protected. |

A record outside the user's scope answers `404`, not `403`, so IDs cannot be probed. The approval inbox covers all companies the user belongs to.

---

## 10. Requisition to PO

```mermaid
flowchart LR
  A[Approved requisition] --> B[Choose items, quantity, supplier]
  B --> C{"Lock items.<br/>Quantity within balance?"}
  C -- No --> X[409 with the balance]
  C -- Yes --> D[PO draft + allocations]
  D --> E[Requisition PARTIALLY or FULLY CONVERTED]
  D --> F[PO submit and approval]
  F --> G[Issue PO]
  F -- Rejected or cancelled --> H[Allocations released, requisition status recalculated]
```

- `balance = approved quantity − active allocations`. The requisition items are locked during the check, so two buyers cannot both take the last quantity.
- Quantity is held from the PO **draft**. An abandoned draft must be cancelled to free it.
- One PO can combine several requisitions of the same project. Each PO line comes from exactly one requisition line.
- The PO uses the same Approval Engine with its own workflow, so a higher price than estimated is reviewed there.
- `revise` on an issued PO moves it to `REVISING` and it needs approval and issuing again. The last issued revision stays valid until then, so the PO holds the larger of the old and new quantity. A revised quantity can never exceed the requisition balance.
- If a change to an issued PO is rejected, the issued PO still stands and keeps its quantities. It can be opened for another change. Only a rejected **new** PO is final.
- A line the supplier already has is set to 0, not removed. The supplier of an issued PO cannot change.
- GST is CGST + SGST or IGST, decided from the supplier's state and the place of supply. The place of supply is the company's own state unless another one is given. Rounding is half-up to 2 decimals per line.

---

## 11. Full lifecycle example

Example workflow: ₹10,000–50,000 → Level 1 Project Manager, Level 2 Department Head. Item: cement at ₹380 + 18% GST.

| # | Action | Rev | Cycle | Status after | Events written |
|---|---|---|---|---|---|
| 1 | Engineer saves, 80 bags, ₹35,872 | 1 | – | DRAFT | DOCUMENT_CREATED |
| 2 | Changes to 100 bags, ₹44,840 | 2 | – | DRAFT | DRAFT_SAVED, DOCUMENT_REVISION_CREATED |
| 3 | Submits | 2 | 1 | PENDING_APPROVAL | DOCUMENT_SUBMITTED, APPROVAL_STARTED, APPROVAL_ASSIGNED (L1) |
| 4 | Project Manager approves | 2 | 1 | PARTIALLY_APPROVED | DOCUMENT_APPROVED (L1), APPROVAL_ASSIGNED (L2) |
| 5 | Department Head returns: "Reduce to 90" | 2 | 1 | RETURNED | DOCUMENT_RETURNED |
| 6 | Engineer saves 90 bags, ₹40,356 | 3 | – | RETURNED | DOCUMENT_UPDATED, DOCUMENT_REVISION_CREATED |
| 7 | Resubmits. Quantity is significant, so Level 1 again | 3 | 2 | PENDING_APPROVAL | DOCUMENT_RESUBMITTED, APPROVAL_STARTED, APPROVAL_ASSIGNED (L1) |
| 8 | Project Manager approves | 3 | 2 | PARTIALLY_APPROVED | DOCUMENT_APPROVED (L1), APPROVAL_ASSIGNED (L2) |
| 9 | Department Head approves | 3 | 2 | APPROVED | DOCUMENT_APPROVED (L2, final) |
| 10 | Buyer makes PO 1 for 60 bags | 3 | – | PARTIALLY_CONVERTED | DOCUMENT_CONVERTED |
| 11 | Buyer tries 40 more | 3 | – | unchanged | none: `409`, balance is 30 |
| 12 | Buyer makes PO 2 for 30 bags | 3 | – | FULLY_CONVERTED | DOCUMENT_CONVERTED |

Each PO then has its own revisions, approval and timeline. Revision 2 and the Cycle 1 approval stay visible forever.

---

## 12. Adding a future module

Example: Finance adds Expense Claim. **No engine code changes.**

1. Add the models in `app/models/expense_claim.py`, with `id` pointing to `documents.id`.
2. Add `app/modules/expense_claims/` with the standard files.
3. Register the type in `events.py`:

```python
document_registry.register(DocumentType(
    code="EXPENSE_CLAIM",
    module="expense_claims",
    label="Expense Claim",
    number_prefix="EXP",
    snapshot=build_snapshot,                 # data stored in each revision
    amount=get_total,                        # used to choose the approval band
    significant_fields=frozenset({"items.amount", "cost_centre_id"}),
    masked_fields=frozenset({"bank_account"}),
    extra_transitions={"APPROVED": {"PAID"}},
    hooks=Hooks(on_approved=mark_ready_for_payment),
))
```

A hook is called as `hook(tenant, document)`, in the same transaction as the decision.

4. The Company Admin creates its approval workflow in the UI.

Numbering, revisions, timeline, inbox, notifications and audit then work. Web and mobile show the claim in the inbox with the general layout, and need only a small component for its item table.

Documents without money (such as Leave Request) use amount 0 and one band.

---

## 13. Web architecture

- Next.js App Router, TypeScript (strict), Tailwind, TanStack Query, React Hook Form, Zod.
- TypeScript types are generated from the backend's OpenAPI file, so a contract change shows up as a build error.
- The browser calls `/api/...` on the web app's own domain, which forwards to Flask. The refresh token stays in an HttpOnly cookie; the access token stays in memory only.
- Zod checks are only for quick feedback. The backend decides. Totals shown while typing are a preview, replaced by the server's figures on save.
- One shared `DocumentDetail` screen gives header, items, financial summary, approval progress, revisions, timeline, attachments and actions. Each type supplies only its item table.
- Buttons come from `available_actions`. A `409` shows "changed by someone else, reload" and never overwrites silently.
- Workflow builder: document type → scope → amount bands → levels → approvers → preview → activate.

## 14. Mobile architecture

- Flutter, Riverpod, Dio, GoRouter, Flutter Secure Storage.
- Flow: `Screen → Riverpod provider → repository → Dio → API`.
- One Dio interceptor adds the token, refreshes it once when expired, and adds the company and idempotency headers.
- First release: login, dashboard, inbox, document details, timeline, requisition create and edit, notifications, profile. Admin setup stays on the web.
- Lists can show the last loaded data when offline, but **approvals need a connection**. A queued approval could act on an old revision.
- Notification taps open the document through a deep link.

---

## 15. Notifications and outbox

1. The business transaction also writes a row to `outbox_events`.
2. After commit, `worker.py` picks rows up (`FOR UPDATE SKIP LOCKED`), so several workers can run safely.
3. It creates in-app notifications and calls the channel adapters: `EmailChannel`, `WhatsAppChannel`, `PushChannel`.
4. Failures are retried with increasing delay, then marked failed for an admin to see. A unique key per event, user and channel prevents repeat rows.

WhatsApp uses Meta's official Cloud API and is off by default. Its webhook checks Meta's signature. WhatsApp messages only **link** to the document; approving by WhatsApp reply is not included.

---

## 16. Security

| Risk | Control |
|---|---|
| Stolen password or token | Argon2id hashes. 15-minute access token. Refresh token changes on each use. The previous one works only until the device has used the new one, so a lost reply does not sign anyone out. After that, using an old one closes the session. |
| User disabled or role changed | Session, user status and permissions are read on every request, so changes apply at once. |
| Password guessing | Rate limits per account and per IP on login and reset. |
| Guessing document IDs (IDOR) | Scope check on every record, UUIDs, row-level security. |
| Approving with only an ID | All the checks in 7.5. |
| Double click, retry | Idempotency key, row locks, one open instance per document. |
| Fake status or totals | Refused in input; calculated by the server. |
| SQL injection | SQLAlchemy bound parameters only. |
| Unsafe files | Type checked by content, size limit, random stored name, download only through a permission-checked API. |
| Changed history | Append-only triggers, and the app's database user has no update or delete right on those tables. |
| Supplier bank details | Account number encrypted in the database. Only the last 4 digits are shown without `suppliers.configure`. Each view and change is audited. Masked in snapshots. |
| Secrets | Environment only. The app refuses to start in production with missing or default secrets. |

`document_events` answers "what happened to this document". `audit_logs` answers "who changed users, roles, workflows or settings, and who logged in".

---

## 17. Roadmap

Each phase ends with passing tests before the next one starts.

| Phase | Delivers | Finished when |
|---|---|---|
| 1 | This document | You approve it |
| 2 | Flask app, database, migrations, errors, logging, OpenAPI, **outbox and audit tables** | Health check and first migration work on a clean database |
| 3 | Login, sessions, companies, projects, users, memberships, **departments** | Super Admin → company → admin → user works through the API |
| 4 | Roles, permissions, isolation | Cross-company and cross-project tests all refused |
| 5 | Document Engine, numbering, attachments | Sample type: revisions, timeline, append-only and parallel numbering tests pass |
| 6 | Approval Engine | Sample type: sequential, parallel, return, delegation, no-approver and simultaneous approval tests pass |
| 7 | CC codes, products, suppliers, categories, units | Ownership checks pass |
| 8 | Requisition and PO | The Section 11 example passes as an automated test |
| 9 | Next.js web app | Same example done through the browser |
| 10 | Flutter app | Requisition and approval done on a simulator |
| 11 | Email, WhatsApp, push channels | A failing channel does not affect approvals |
| 12 | Load, security and backup tests, deployment guides | Checklist signed off |

Two changes from your order, both because the Approval Engine needs them: outbox and audit tables move to Phase 2, and departments move to Phase 3.

---

## 18. Agreed answers

The defaults below were accepted on 2026-12-27.

| # | Question | Agreed answer |
|---|---|---|
| 1 | Can a person approve their own document, e.g. a Project Manager's own requisition? | No. If they are the only approver, it is reported as a setup error, so another approver must be configured. |
| 2 | Can a PO be made without a requisition? | No |
| 3 | Can a rejected requisition be edited and sent again? | No, rejection is final. "Return" is for corrections. |
| 4 | Do numbers restart every April, separately for each project? | Yes, e.g. `REQ/KOL01/26-27/0001` |
| 5 | Can the Super Admin see every company's documents? | Yes, view only |
