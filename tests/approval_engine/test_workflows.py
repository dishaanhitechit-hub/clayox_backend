"""Setting up workflows."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models.audit_log import AuditLog
from tests.approval_engine.conftest import (
    APPROVER, Firm, band, done, level, role_in_project, tasks, user,
)
from tests.approval_engine.test_decisions import at_once


@pytest.fixture
def staff(firm):
    firm.a, firm.b = (firm.person(n, (APPROVER, "project", "Approver")) for n in ("A", "B"))
    return firm


def put(firm, row, *levels, **fields):
    return firm.admin("PUT", f"approvals/workflows/{row['id']}", {
        "name": row["name"], "row_version": row["row_version"],
        "rules": [band(0, None, *levels)]} | fields)


def activation(firm, row):
    return firm.admin("POST", f"approvals/workflows/{row['id']}/activate",
                      {"row_version": row["row_version"]})


@pytest.mark.parametrize("bands, message", [
    ([(0, 100)], "No band covers amounts above 100.00. "),
    ([(5, None)], "No band covers amounts above 0 up to 5.00"),
    ([(0, 100), (200, None)], "No band covers amounts above 100.00 up to 200.00"),
    ([(0, 100), (50, None)], "Amount band 2 overlaps"),
    ([(0, None), (50, None)], "Amount band 2 overlaps"),
])
def test_bands_must_cover_every_amount_once(staff, bands, message):
    row = staff.workflow(rules=[band(low, high, level(user(staff.a))) for low, high in bands],
                         activate=False)
    refused = activation(staff, row)
    assert refused.json["error"]["code"] == "WORKFLOW_NOT_READY"
    assert any(message in text for text in refused.json["error"]["fields"]["rules"])
    assert staff.submitted()["status"] == "SUBMITTED"  # a draft has no effect


@pytest.mark.parametrize("change, field", [
    ({"approvers": []}, "approvers"),
    ({"approvers": [{"type": "USER"}]}, "approvers.0.user_id"),
    ({"approvers": [{"type": "DEPARTMENT_HEAD", "user_id": "{a}"}]}, "approvers.0.user_id"),
    ({"approvers": [{"type": "MAGIC"}]}, "approvers.0.type"),
    ({"completion": "MIN_N"}, "min_approvals"),
    ({"completion": "ALL", "min_approvals": 1}, "min_approvals"),
    ({"completion": "MIN_N", "min_approvals": 2}, "min_approvals"),
    ({"sla_hours": 0}, "sla_hours"),
])
def test_invalid_levels_are_refused(staff, change, field):
    body = level(user(staff.a)) | change
    for slot in body["approvers"]:
        if slot.get("user_id") == "{a}":
            slot["user_id"] = staff.a.id
    reply = staff.admin("POST", "approvals/workflows", {
        "name": "x", "doc_type": "MEMO", "rules": [band(0, None, body)]})
    assert reply.status_code == 422
    assert f"rules.0.levels.0.{field}" in reply.json["error"]["fields"]


@pytest.mark.parametrize("limit", ["1e30", "10.005", "-1", "NaN"])
def test_wrong_amounts_are_refused(staff, limit):
    reply = staff.admin("POST", "approvals/workflows", {
        "name": "x", "doc_type": "MEMO", "rules": [band(0, limit, level(user(staff.a)))]})
    assert reply.status_code == 422
    assert "rules.0.max_amount" in reply.json["error"]["fields"]


def test_nothing_from_another_company_can_be_used(staff, memos, root_here):
    other = Firm(memos, root_here)
    foreign = other.workflow(level(user(other.writer)))
    good = {"name": "x", "doc_type": "MEMO", "rules": [band(0, None, level(user(staff.a)))]}
    for bad in ({"project_id": other.project["id"]}, {"doc_type": "NOTHING"},
                {"rules": [band(0, None, level(user(other.writer)))]},
                {"rules": [band(0, None, level(role_in_project(other, "Engineer")))]}):
        assert staff.admin("POST", "approvals/workflows", good | bad).status_code == 422, bad
    assert staff.admin("GET", f"approvals/workflows/{foreign['id']}").status_code == 404
    assert activation(staff, foreign).status_code == 404
    assert put(staff, foreign, level(user(staff.a))).status_code == 404
    assert staff.a("GET", "approvals/workflows").status_code == 403


def test_editing_makes_a_version_and_running_approvals_keep_theirs(staff):
    first = staff.workflow(level(user(staff.a)), level(user(staff.b)))
    running = staff.submitted()
    draft = put(staff, first, level(user(staff.b))).json["data"]
    assert (draft["version"], draft["status"]) == (2, "DRAFT")
    assert draft["id"] != first["id"] and draft["family_id"] == first["family_id"]
    assert put(staff, first, level(user(staff.b))).json["error"]["code"] == "DRAFT_EXISTS"
    # Changing a draft changes it in place.
    same = put(staff, draft, level(user(staff.b)), name="Better").json["data"]
    assert (same["id"], same["name"]) == (draft["id"], "Better")
    assert activation(staff, draft).status_code == 409  # an old row_version

    staff.activate(same)
    assert staff.admin.ok("GET", f"approvals/workflows/{first['id']}")["status"] == "INACTIVE"
    assert not tasks(staff.a, staff.submitted())
    done(staff.a, running)
    assert staff.status(running) == "PARTIALLY_APPROVED"
    done(staff.b, running)
    assert staff.status(running) == "APPROVED"


def test_a_version_for_later_leaves_no_gap(staff):
    first = staff.workflow(level(user(staff.a)))
    start = date.today() + timedelta(30)
    draft = put(staff, first, level(user(staff.b)), effective_from=str(start)).json["data"]
    staff.activate(draft)
    old = staff.admin.ok("GET", f"approvals/workflows/{first['id']}")
    assert (old["status"], old["effective_to"]) == ("ACTIVE", str(start - timedelta(1)))
    assert tasks(staff.a, staff.submitted())


def test_two_workflows_for_the_same_documents(staff):
    staff.workflow(level(user(staff.a)), effective_to=str(date.today() + timedelta(9)))
    second = staff.workflow(level(user(staff.b)), activate=False)
    assert activation(staff, second).json["error"]["code"] == "WORKFLOW_OVERLAP"
    later = staff.workflow(level(user(staff.b)), activate=False,
                           effective_from=str(date.today() + timedelta(10)))
    assert activation(staff, later).status_code == 200
    ended = staff.workflow(level(user(staff.b)), activate=False,
                           effective_to=str(date.today() - timedelta(2)))
    assert activation(staff, ended).json["error"]["code"] == "WORKFLOW_NOT_READY"


def test_simultaneous_activation(staff):
    rows = [staff.workflow(level(user(staff.a)), activate=False) for _ in range(3)]
    replies = at_once(*(lambda row=row: activation(staff, row) for row in rows))
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409]


def test_the_most_specific_workflow_wins(staff):
    department = staff.admin.ok("POST", "departments", {"name": "Civil"})["id"]
    people = {name: staff.person(name, (APPROVER, "project", "Approver"))
              for name in ("company", "department", "project", "both")}
    here = staff.project["id"]
    scopes = {"company": {}, "department": {"department_id": department},
              "project": {"project_id": here},
              "both": {"project_id": here, "department_id": department}}

    def chosen(**kwargs):
        memo = staff.submitted(**kwargs)
        return [name for name, person in people.items() if tasks(person, memo)]

    staff.workflow(level(user(people["company"])), **scopes["company"])
    assert chosen(department_id=department) == ["company"]
    for name in ("department", "project", "both"):
        staff.workflow(level(user(people[name])), **scopes[name])
        assert chosen(department_id=department) == [name]
    assert chosen() == ["project"]


def test_deactivate_and_delete(staff):
    active = staff.workflow(level(user(staff.a)))
    path = f"approvals/workflows/{active['id']}"
    assert staff.admin("DELETE", path).json["error"]["code"] == "WORKFLOW_IN_USE"
    staff.admin.ok("POST", f"{path}/deactivate", {"row_version": active["row_version"]})
    assert staff.submitted()["status"] == "SUBMITTED"
    draft = staff.workflow(level(user(staff.a)), activate=False)
    staff.admin.ok("DELETE", f"approvals/workflows/{draft['id']}")
    assert staff.admin("GET", f"approvals/workflows/{draft['id']}").status_code == 404


def test_preview_shows_who_would_approve(staff):
    row = staff.workflow(activate=False, rules=[
        band(0, 100, level(user(staff.a))),
        band(100, None, level(role_in_project(staff, "Approver")),
             level({"type": "DEPARTMENT_HEAD"}, name="Head"))])
    path = f"approvals/workflows/{row['id']}/preview"
    body = {"project_id": staff.project["id"], "amount": "100.01"}
    shown = staff.admin.ok("POST", path, body)
    assert shown["min_amount"] == "100.00" and shown["max_amount"] is None
    first, second = shown["levels"]
    assert [person["full_name"] for person in first["approvers"]] == ["A", "B"]
    assert first["problem"] is None and "no department" in second["problem"]
    shown = staff.admin.ok("POST", path, body | {"requester_user_id": staff.a.id})
    assert [person["full_name"] for person in shown["levels"][0]["approvers"]] == ["B"]
    assert len(staff.admin.ok("POST", path, body | {"amount": "100"})["levels"]) == 1
    assert staff.admin.ok("GET", "approvals/instances") == []


def test_setup_is_audited_and_roles_in_use_are_kept(staff, memos):
    row = staff.workflow(level(role_in_project(staff, "Spare")))
    with memos.app_context():
        actions = db.session.scalars(select(AuditLog.action).where(
            AuditLog.entity_id == row["id"]).order_by(AuditLog.id)).all()
    assert actions == ["approval_workflow.created", "approval_workflow.activated"]
    kept = staff.admin("DELETE", f"roles/{staff.role('Spare')}")
    assert kept.json["error"]["code"] == "ROLE_IN_USE"


def test_workflow_rights_do_not_include_approving(staff):
    """Someone who sets up approvals cannot make themselves an approver."""
    clerk = staff.person("Clerk", (["approvals.view", "approvals.configure"], None, "Clerk"))
    row = clerk.ok("POST", "approvals/workflows", {
        "name": "Mine", "doc_type": "MEMO", "rules": [band(0, None, level(user(clerk)))]})
    clerk.ok("POST", f"approvals/workflows/{row['id']}/activate",
             {"row_version": row["row_version"]})
    memo = staff.submitted()
    assert memo["status"] == "SUBMITTED" and not tasks(clerk, memo)
    # They can choose roles and people by name, without the roles and users modules.
    assert clerk("GET", "roles").status_code == clerk("GET", "users").status_code == 403
    assert set(clerk.ok("GET", "approvals/roles?q=approver")[0]) == {"id", "name"}
    assert clerk.ok("GET", "approvals/colleagues?q=wendy")[0]["full_name"] == "Wendy Writer"
    assert staff.a("GET", "approvals/roles").status_code == 403


def test_document_types_are_listed(staff):
    assert {"code": "MEMO", "label": "Memo", "module": "memos"} in staff.a.ok(
        "GET", "documents/types")
