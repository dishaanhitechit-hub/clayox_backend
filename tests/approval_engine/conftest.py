"""A made-up document type, 'memos', that is approved like a real one."""
import copy
from decimal import Decimal
from uuid import UUID

import pytest
from flask import g, request
from flask_smorest import Blueprint

from app.core.approval_engine import service as approvals
from app.core.authorization import check_project, require_permission
from app.core.document_engine import registry, service
from app.extensions import db
from tests.helpers import Caller, add_user, app_with_module, company, unique

CONTENT = {}
HOOKS = []  # (hook, document id)
FAILING = set()  # document ids whose hook fails
APPROVER = ["memos.view", "memos.approve", "memos.reject", "memos.return"]
WRITER = ["memos.view", "memos.create", "memos.edit", "memos.submit", "memos.cancel"]


@pytest.fixture(scope="session")
def memos(app, owner_engine):
    blp = Blueprint("memos", __name__, url_prefix="/api/memos")

    def reply(document):
        db.session.commit()
        return {"data": {"id": str(document.id), "row_version": document.row_version,
                         "status": document.status, "revision": document.current_revision}}

    def fill(document):
        CONTENT[document.id] = copy.deepcopy(request.json["content"])

    def opened(document_id, action):
        document = service.lock(g.tenant, document_id, "MEMO")
        check_project(g.tenant, "memos", action, document.project_id)
        return document

    @blp.post("")
    @require_permission("memos", "create")
    def create():
        body = request.json
        check_project(g.tenant, "memos", "create", UUID(body["project_id"]))
        return reply(service.create(g.tenant, "MEMO", UUID(body["project_id"]), fill,
                                    department_id=body.get("department_id")))

    @blp.put("/<uuid:document_id>")
    @require_permission("memos", "edit")
    def save(document_id):
        return reply(service.save(g.tenant, opened(document_id, "edit"),
                                  request.json["row_version"], fill))

    @blp.post("/<uuid:document_id>/submit")
    @require_permission("memos", "submit")
    def submit(document_id):
        return reply(approvals.submit(g.tenant, opened(document_id, "submit"),
                                      request.json["row_version"]))

    @blp.post("/<uuid:document_id>/cancel")
    @require_permission("memos", "cancel")
    def cancel(document_id):
        return reply(service.transition(g.tenant, opened(document_id, "cancel"), "CANCELLED"))

    def hook(name):
        def run(tenant, document):
            if str(document.id) in FAILING:
                raise RuntimeError("module failed")
            HOOKS.append((name, str(document.id)))
        return run

    registry.register(registry.DocumentType(
        code="MEMO", module="memos", label="Memo", number_prefix="MEM",
        snapshot=lambda document: CONTENT[document.id],
        amount=lambda document: Decimal(CONTENT[document.id]["total"]),
        title=lambda document: CONTENT[document.id].get("subject"),
        significant_fields=frozenset({"items.quantity", "supplier"}),
        hooks=registry.Hooks(on_approved=hook("approved"), on_rejected=hook("rejected"),
                             on_returned=hook("returned")),
    ))
    actions = ("view", "create", "edit", "submit", "cancel", "approve", "reject", "return")
    with app_with_module(owner_engine, blp, "memos", actions) as sample:
        yield sample
    registry._types.pop("MEMO")


class Firm:
    """A company in which people are added with roles, and memos are written."""

    def __init__(self, app, root):
        self.app, self.root = app, root
        base = company(app, root)
        self.id, self.admin, self.project = base.id, base.admin, base.project
        self.roles, self.held = {}, {}
        self.writer = self.person("Wendy Writer", (WRITER, "project", "Engineer"))

    def role(self, name, permissions=APPROVER):
        if name not in self.roles:
            self.roles[name] = self.admin.ok("POST", "roles", {
                "name": name, "permissions": list(permissions)})["id"]
        return self.roles[name]

    def person(self, full_name, *roles, member=True, **fields) -> Caller:
        """roles: (permissions, "project" or None, role name)"""
        caller = add_user(self.app, self.admin, full_name=full_name, **fields)
        caller.name = full_name
        if member:
            self.join(caller)
        self.give(caller, *roles)
        return caller

    def join(self, caller, project=None):
        self.admin.ok("POST", f"projects/{(project or self.project)['id']}/members",
                      {"user_id": caller.id})

    def give(self, caller, *roles):
        """Replaces the person's roles."""
        version = self.admin.ok("GET", f"users/{caller.id}/assignments")["row_version"]
        self.admin.ok("PUT", f"users/{caller.id}/assignments", {
            "row_version": version, "assignments": [{
                "role_id": self.role(name, permissions),
                "project_id": self.project["id"] if where == "project" else where,
            } for permissions, where, name in roles]})

    def workflow(self, *levels, activate=True, rules=None, **fields) -> dict:
        body = {"name": unique("Flow "), "doc_type": "MEMO",
                "rules": rules or [band(0, None, *levels)]} | fields
        row = self.admin.ok("POST", "approvals/workflows", body)
        return self.activate(row) if activate else row

    def activate(self, row):
        return self.admin.ok("POST", f"approvals/workflows/{row['id']}/activate",
                             {"row_version": row["row_version"]})

    def memo(self, total="100", writer=None, project=None, department_id=None, **content):
        content = {"subject": "Cement", "total": total, "supplier": "S1", "note": "",
                   "items": [{"id": "a", "quantity": "80"}]} | content
        saved = (writer or self.writer).ok("POST", "memos", {
            "project_id": (project or self.project)["id"], "content": content,
            "department_id": department_id})
        return saved | {"content": content}

    def edit(self, memo, writer=None, **content):
        caller = writer or self.writer
        memo["content"] = memo["content"] | content
        version = caller.ok("GET", f"documents/{memo['id']}")["row_version"]
        saved = caller.ok("PUT", f"memos/{memo['id']}",
                          {"content": memo["content"], "row_version": version})
        memo.update(saved)
        return memo

    def submit(self, memo, writer=None):
        caller = writer or self.writer
        version = caller.ok("GET", f"documents/{memo['id']}")["row_version"]
        memo.update(caller.ok("POST", f"memos/{memo['id']}/submit", {"row_version": version}))
        return memo

    def submitted(self, *args, **kwargs):
        return self.submit(self.memo(*args, **kwargs), kwargs.get("writer"))

    def status(self, memo):
        return self.writer.ok("GET", f"documents/{memo['id']}")["status"]

    def events(self, memo):
        return [row["event_type"] for row in
                self.writer.ok("GET", f"documents/{memo['id']}/history?page_size=100")]

    def cycles(self, memo):
        return self.writer.ok("GET", f"approvals/history?document_id={memo['id']}")

    def instance(self, memo):
        return next(row for row in self.admin.ok("GET", "approvals/instances?page_size=100")
                    if row["document"]["id"] == memo["id"])


def band(low, high, *levels):
    return {"min_amount": str(low), "max_amount": None if high is None else str(high),
            "levels": list(levels)}


def level(*approvers, completion="ALL", **fields):
    return {"completion": completion, "approvers": list(approvers)} | fields


def role_in_project(firm, name, holder_rule="ANY"):
    return {"type": "ROLE_IN_PROJECT", "role_id": firm.role(name), "holder_rule": holder_rule}


def user(caller):
    return {"type": "USER", "user_id": caller.id}


def tasks(caller, memo, status="PENDING"):
    return caller.ok("GET", f"approvals/tasks?document_id={memo['id']}&status={status}")


def act(caller, memo, action, remarks="ok", revision=None, task=None, **extra):
    """The person's open task on this memo, sent to the API."""
    task = task or tasks(caller, memo)[0]
    body = {"revision_no": revision or memo["revision"], "remarks": remarks} | extra
    return caller("POST", f"approvals/tasks/{task['id']}/{action}", body)


def done(caller, memo, action="approve", **kwargs):
    response = act(caller, memo, action, **kwargs)
    assert response.status_code == 200, response.json
    return response.json["data"]


@pytest.fixture(scope="session")
def root_here(memos, root):
    return Caller(memos, root.email)


@pytest.fixture
def firm(memos, root_here):
    return Firm(memos, root_here)
