"""A made-up document type, 'letters', that uses the engine like a real module."""
import copy
from decimal import Decimal

import pytest
from flask import g, request
from flask_smorest import Blueprint

from app.core.authorization import check_project, require_permission
from app.core.document_engine import registry, service
from app.extensions import db
from tests.helpers import Caller, add_user, app_with_module, company, give_roles

CONTENT = {}  # stands in for the module's own tables


@pytest.fixture(scope="session")
def letters(app, owner_engine):
    blp = Blueprint("letters", __name__, url_prefix="/api/letters")

    def reply(document):
        db.session.commit()
        return {"data": {"id": str(document.id), "row_version": document.row_version,
                         "status": document.status, "revision": document.current_revision,
                         "number": document.doc_number}}

    def fill(document):
        CONTENT[document.id] = copy.deepcopy(request.json["content"])
        if request.json.get("crash"):
            raise RuntimeError("module failed")

    @blp.post("")
    @require_permission("letters", "create")
    def create():
        check_project(g.tenant, "letters", "create", _uuid(request.json["project_id"]))
        return reply(service.create(g.tenant, "LETTER", request.json["project_id"], fill))

    @blp.put("/<uuid:document_id>")
    @require_permission("letters", "edit")
    def save(document_id):
        document = service.lock(g.tenant, document_id, "LETTER")
        check_project(g.tenant, "letters", "edit", document.project_id)
        return reply(service.save(g.tenant, document, request.json["row_version"], fill))

    @blp.post("/<uuid:document_id>/move")
    @require_permission("letters", "view")
    def move(document_id):
        """Stands in for submit, cancel and the Approval Engine."""
        document = service.lock(g.tenant, document_id, "LETTER")
        check_project(g.tenant, "letters", "view", document.project_id)
        return reply(service.transition(g.tenant, document, request.json["status"],
                                        remarks=request.json.get("remarks")))

    registry.register(registry.DocumentType(
        code="LETTER", module="letters", label="Letter", number_prefix="LTR",
        snapshot=lambda document: CONTENT[document.id],
        amount=lambda document: Decimal(CONTENT[document.id].get("total", "0")),
        title=lambda document: CONTENT[document.id].get("subject"),
        masked_fields=frozenset({"pin"}),
        extra_transitions={"APPROVED": {"POSTED"}},
    ))
    actions = ("view", "create", "edit", "submit", "cancel")
    with app_with_module(owner_engine, blp, "letters", actions) as sample:
        yield sample
    registry._types.pop("LETTER")


def _uuid(value):
    import uuid
    return uuid.UUID(value)


@pytest.fixture(scope="session")
def firm(letters, root):
    root = Caller(letters, root.email)
    firm = company(letters, root)
    firm.root = root
    firm.writer, firm.reader, firm.stranger = (
        add_user(letters, firm.admin) for _ in range(3))
    for person, permissions in (
        (firm.writer, ["letters.view", "letters.create", "letters.edit", "letters.submit"]),
        (firm.reader, ["letters.view"]),
    ):
        firm.admin.ok("POST", f"projects/{firm.project['id']}/members", {"user_id": person.id})
        give_roles(firm.admin, person.id, (permissions, firm.project["id"]))
    return firm


@pytest.fixture
def letter(firm):
    return new_letter(firm)


def new_letter(firm, **content):
    content = {"subject": "Hello", "total": "10.00", "pin": "1234", "items": [
        {"id": "a", "name": "Cement", "quantity": "80"},
        {"id": "b", "name": "Sand", "quantity": "5"},
    ]} | content
    saved = firm.writer.ok("POST", "letters",
                           {"project_id": firm.project["id"], "content": content})
    return saved | {"content": content}
