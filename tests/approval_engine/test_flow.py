"""Levels, returns, carried approvals, blocked approvals."""
import io

import pytest

from tests.approval_engine.conftest import (
    APPROVER, FAILING, HOOKS, WRITER, act, band, done, level, role_in_project, tasks, user,
)


@pytest.fixture
def two_levels(firm):
    """Level 1 Project Manager, level 2 Department Head."""
    firm.pm = firm.person("Paul Manager", (APPROVER, "project", "Project Manager"))
    firm.head = firm.person("Hana Head", (APPROVER, "project", "Approver"))
    firm.department = firm.admin.ok("POST", "departments", {
        "name": "Civil", "head_user_id": firm.head.id})["id"]
    firm.levels = (level(role_in_project(firm, "Project Manager"), name="Project"),
                   level({"type": "DEPARTMENT_HEAD"}, name="Department"))
    return firm


def test_the_example_from_the_design(two_levels):
    """ARCHITECTURE.md section 11, steps 1 to 9."""
    firm = two_levels
    firm.workflow(*firm.levels)
    memo = firm.memo("35872", department_id=firm.department)
    firm.edit(memo, total="44840", items=[{"id": "a", "quantity": "100"}])
    firm.submit(memo)
    assert memo["status"] == "PENDING_APPROVAL"
    assert tasks(firm.head, memo) == []
    task = done(firm.pm, memo)
    assert task["status"] == "APPROVED" and task["available_actions"] == []
    assert firm.status(memo) == "PARTIALLY_APPROVED"
    done(firm.head, memo, "return", remarks="Reduce to 90")
    assert firm.status(memo) == "RETURNED"
    assert ("returned", memo["id"]) in HOOKS

    firm.edit(memo, total="40356", items=[{"id": "a", "quantity": "90"}])
    firm.submit(memo)
    done(firm.pm, memo)
    done(firm.head, memo)
    assert firm.status(memo) == "APPROVED"
    assert HOOKS.count(("approved", memo["id"])) == 1
    assert firm.events(memo) == [
        "DOCUMENT_CREATED", "DRAFT_SAVED", "DOCUMENT_REVISION_CREATED",
        "DOCUMENT_SUBMITTED", "APPROVAL_STARTED", "APPROVAL_ASSIGNED",
        "DOCUMENT_APPROVED", "APPROVAL_ASSIGNED", "DOCUMENT_RETURNED",
        "DOCUMENT_UPDATED", "DOCUMENT_REVISION_CREATED",
        "DOCUMENT_RESUBMITTED", "APPROVAL_STARTED", "APPROVAL_ASSIGNED",
        "DOCUMENT_APPROVED", "APPROVAL_ASSIGNED", "DOCUMENT_APPROVED"]
    first, second = firm.cycles(memo)
    assert (first["status"], first["revision_no"]) == ("RETURNED", 2)
    assert (second["status"], second["revision_no"]) == ("APPROVED", 3)
    assert [row["status"] for row in first["levels"]] == ["COMPLETED", "STOPPED"]
    assert first["levels"][1]["tasks"][0]["remarks"] == "Reduce to 90"
    assert [entry["action"] for entry in second["entries"]] == [
        "STARTED", "ASSIGNED", "APPROVED", "LEVEL_COMPLETED",
        "ASSIGNED", "APPROVED", "LEVEL_COMPLETED"]


@pytest.mark.parametrize("amount, approver", [
    ("0", "small"), ("10000.00", "small"), ("10000.01", "big"), ("10000.50", "big"),
    ("50000", "big"), ("50000.01", "huge"), ("900000000", "huge")])
def test_amount_bands_have_no_gaps(firm, amount, approver):
    people = {name: firm.person(name, (APPROVER, "project", "Approver"))
              for name in ("small", "big", "huge")}
    firm.workflow(rules=[band(0, 10000, level(user(people["small"]))),
                         band(50000, None, level(user(people["huge"]))),
                         band(10000, 50000, level(user(people["big"])))])
    memo = firm.submitted(amount)
    assert [name for name, person in people.items() if tasks(person, memo)] == [approver]


def test_parallel_level_needs_everyone(firm):
    one, two = (firm.person(n, (APPROVER, "project", "Approver")) for n in ("One", "Two"))
    firm.workflow(level(user(one), user(two)))
    memo = firm.submitted()
    done(one, memo)
    assert firm.status(memo) == "PENDING_APPROVAL"
    done(two, memo)
    assert firm.status(memo) == "APPROVED"


@pytest.mark.parametrize("holder_rule, people_needed", [("ANY", 1), ("EVERY", 2)])
def test_one_role_with_two_holders(firm, holder_rule, people_needed):
    one, two = (firm.person(n, (APPROVER, "project", "Finance")) for n in ("One", "Two"))
    firm.workflow(level(role_in_project(firm, "Finance", holder_rule)))
    memo = firm.submitted()
    done(one, memo)
    if people_needed == 1:
        assert firm.status(memo) == "APPROVED"
        assert [t["status"] for t in tasks(two, memo, "CLOSED")] == ["CLOSED"]
    else:
        assert firm.status(memo) == "PENDING_APPROVAL"
        done(two, memo)
        assert firm.status(memo) == "APPROVED"


def test_any_and_minimum_number(firm):
    people = [firm.person(n, (APPROVER, "project", "Approver")) for n in ("A", "B", "C")]
    firm.workflow(level(*map(user, people), completion="MIN_N", min_approvals=2),
                  level(*map(user, people), completion="ANY"))
    memo = firm.submitted()
    done(people[0], memo)
    assert firm.status(memo) == "PENDING_APPROVAL"
    done(people[2], memo)
    assert firm.status(memo) == "PARTIALLY_APPROVED"
    assert tasks(people[1], memo, "CLOSED")
    done(people[1], memo)  # level 2
    assert firm.status(memo) == "APPROVED"


def test_one_person_in_two_places(firm):
    both = firm.person("Both", (APPROVER, "project", "Manager"))
    other = firm.person("Other", (APPROVER, "project", "Approver"))
    firm.workflow(level(role_in_project(firm, "Manager"), user(both)), project_id=None)
    memo = firm.submitted()
    assert len(tasks(both, memo)) == 1  # one decision covers both places
    done(both, memo)
    assert firm.status(memo) == "APPROVED"
    # But "at least 2" means two different people.
    two = [role_in_project(firm, "Manager"), user(both), user(other)]
    row = firm.workflow(level(*two[:2], completion="MIN_N", min_approvals=2), activate=False,
                        project_id=firm.project["id"])
    firm.activate(row)
    assert firm.submitted()["status"] == "SUBMITTED"
    assert "2 different people" in firm.admin.ok(
        "GET", "approvals/instances?status=CONFIG_ERROR")[0]["problems"][0]["reason"]


def test_reject_is_final(two_levels):
    firm = two_levels
    firm.workflow(*firm.levels)
    memo = firm.submitted(department_id=firm.department)
    assert act(firm.pm, memo, "reject", remarks=" ").status_code == 422
    done(firm.pm, memo, "reject", remarks="Not needed")
    assert firm.status(memo) == "REJECTED"
    assert ("rejected", memo["id"]) in HOOKS
    version = firm.writer.ok("GET", f"documents/{memo['id']}")["row_version"]
    again = firm.writer("POST", f"memos/{memo['id']}/submit", {"row_version": version})
    assert again.json["error"]["code"] == "STATUS_NOT_ALLOWED"


def returned_after_level_one(firm, policy, **fields):
    firm.workflow(*firm.levels, minor_change_policy=policy, **fields)
    memo = firm.submitted("500", department_id=firm.department)
    done(firm.pm, memo)
    done(firm.head, memo, "return", remarks="Fix it")
    return memo


def attach(firm, memo):
    firm.writer.ok("POST", f"documents/{memo['id']}/attachments",
                   data={"file": (io.BytesIO(b"%PDF-1.7 x"), "a.pdf")})


@pytest.mark.parametrize("policy, change, kept", [
    ("CARRY_FORWARD", {}, True),
    ("CARRY_FORWARD", {"note": "typo"}, True),
    ("RESTART", {"note": "typo"}, False),
    ("CARRY_FORWARD", {"items": [{"id": "a", "quantity": "81"}]}, False),
    ("CARRY_FORWARD", {"items": [{"id": "a", "quantity": "80"},
                                 {"id": "b", "quantity": "1"}]}, False),
    ("CARRY_FORWARD", {"items": []}, False),
    ("CARRY_FORWARD", {"supplier": "S2"}, False),
    ("CARRY_FORWARD", {"total": "499"}, False),
    ("CARRY_FORWARD", "file", False),
])
def test_what_is_kept_after_a_return(two_levels, policy, change, kept):
    firm = two_levels
    memo = returned_after_level_one(firm, policy)
    if change == "file":
        attach(firm, memo)
    elif change:
        firm.edit(memo, **change)
    firm.submit(memo)
    assert bool(tasks(firm.pm, memo)) is not kept
    assert bool(tasks(firm.head, memo)) is kept
    assert ("APPROVALS_CARRIED_FORWARD" in firm.events(memo)) is kept
    if kept:
        assert [row["status"] for row in firm.cycles(memo)[1]["levels"]] == [
            "CARRIED_FORWARD", "ACTIVE"]
        done(firm.head, memo)
        assert firm.status(memo) == "APPROVED"


def test_significant_change_in_an_earlier_revision_still_counts(two_levels):
    firm = two_levels
    memo = returned_after_level_one(firm, "CARRY_FORWARD")
    firm.edit(memo, supplier="S2")
    firm.edit(memo, note="only a typo")
    firm.submit(memo)
    assert tasks(firm.pm, memo) and not tasks(firm.head, memo)


def test_changed_workflow_starts_again(two_levels):
    firm = two_levels
    memo = returned_after_level_one(firm, "CARRY_FORWARD")
    current = firm.admin.ok("GET", "approvals/workflows?status=ACTIVE")[0]
    draft = firm.admin.ok("PUT", f"approvals/workflows/{current['id']}", {
        "name": "New", "rules": [band(0, None, *firm.levels)],
        "minor_change_policy": "CARRY_FORWARD", "row_version": current["row_version"]})
    firm.activate(draft)
    firm.submit(memo)
    assert tasks(firm.pm, memo) and not tasks(firm.head, memo)


def test_no_workflow_blocks_until_an_admin_fixes_it(firm):
    memo = firm.submitted()
    assert memo["status"] == "SUBMITTED"
    instance = firm.instance(memo)
    assert instance["status"] == "CONFIG_ERROR"
    assert "no active workflow for Memo" in instance["problems"][0]["reason"]
    still = firm.admin.ok("POST", f"approvals/instances/{instance['id']}/retry", {})
    assert still["status"] == "CONFIG_ERROR"
    boss = firm.person("Boss", (APPROVER, "project", "Approver"))
    firm.workflow(level(user(boss)))
    fixed = firm.admin.ok("POST", f"approvals/instances/{instance['id']}/retry", {})
    assert fixed["status"] == "PENDING"
    assert [t["assignee"]["full_name"] for t in fixed["waiting_for"]] == ["Boss"]
    again = firm.admin("POST", f"approvals/instances/{instance['id']}/retry", {})
    assert again.json["error"]["code"] == "NOT_BLOCKED"
    done(boss, memo)
    assert firm.status(memo) == "APPROVED"


def test_nobody_approves_their_own_document(firm):
    """A Project Manager who writes a memo is not its approver."""
    pm = firm.person("PM", (APPROVER + WRITER, "project", "Project Manager"))
    firm.workflow(level(role_in_project(firm, "Project Manager")))
    memo = firm.submitted(writer=pm)
    assert memo["status"] == "SUBMITTED"
    assert "only the requester" in firm.instance(memo)["problems"][0]["reason"]
    second = firm.person("Second PM", (APPROVER, "project", "Project Manager"))
    firm.admin.ok("POST", f"approvals/instances/{firm.instance(memo)['id']}/retry", {})
    assert not tasks(pm, memo) and tasks(second, memo)


def test_a_helper_cannot_submit_so_that_the_author_can_approve(firm):
    author = firm.person("Author", (APPROVER + WRITER, "project", "Project Manager"))
    firm.workflow(level(role_in_project(firm, "Project Manager")))
    memo = firm.submit(firm.memo(writer=author), writer=firm.writer)
    assert memo["status"] == "SUBMITTED" and not tasks(author, memo)


def test_a_missing_approver_at_a_later_level_is_found_at_submission(two_levels):
    firm = two_levels
    firm.workflow(*firm.levels)
    memo = firm.submitted()  # no department
    assert memo["status"] == "SUBMITTED" and not tasks(firm.pm, memo)
    assert firm.instance(memo)["problems"] == [
        {"level_no": 2, "reason": "Department head: the document has no department."}]


def test_approver_lost_midway_never_skips_the_level(two_levels):
    firm = two_levels
    firm.workflow(*firm.levels)
    memo = firm.submitted(department_id=firm.department)
    firm.give(firm.head)  # loses the right to approve
    done(firm.pm, memo)
    instance = firm.instance(memo)
    assert (instance["status"], instance["current_level"]) == ("CONFIG_ERROR", 2)
    assert firm.status(memo) == "PARTIALLY_APPROVED"  # the first approval is kept
    path = f"approvals/instances/{instance['id']}/retry"
    for person, why in ((firm.writer, "own document"), (firm.head, "does not have the right")):
        refused = firm.admin("POST", path, {"user_id": person.id, "remarks": "x"})
        assert why in refused.json["error"]["fields"]["user_id"][0]
    stand_in = firm.person("Stan", (APPROVER, "project", "Approver"))
    people = firm.admin.ok("GET", f"approvals/instances/{instance['id']}/candidates")
    assert [person["full_name"] for person in people] == ["Paul Manager", "Stan"]
    assert firm.admin("POST", path, {"user_id": stand_in.id}).status_code == 422  # no reason
    fixed = firm.admin.ok("POST", path, {"user_id": stand_in.id, "remarks": "Hana left"})
    assert fixed["status"] == "PENDING" and fixed["problems"] == []
    done(stand_in, memo)
    assert firm.status(memo) == "APPROVED"


def test_approvers_are_found_when_the_level_starts(two_levels):
    firm = two_levels
    firm.workflow(*firm.levels)
    memo = firm.submitted(department_id=firm.department)
    new = firm.person("New Head", (APPROVER, "project", "Approver"))
    row = firm.admin.ok("GET", f"departments/{firm.department}")
    firm.admin.ok("PUT", f"departments/{firm.department}", {
        "name": row["name"], "is_active": True, "head_user_id": new.id,
        "row_version": row["row_version"]})
    done(firm.pm, memo)
    assert tasks(new, memo) and not tasks(firm.head, memo)


def test_reporting_manager_and_company_role(firm):
    manager = firm.person("Manager", (APPROVER, None, "Everywhere"))
    writer = firm.person("Junior", (WRITER, "project", "Engineer"), reports_to_user_id=manager.id)
    finance = firm.person("Fin", (APPROVER, None, "Finance"), member=False)
    firm.person("Not company wide", (APPROVER, "project", "Finance"))
    firm.workflow(level({"type": "REPORTING_MANAGER"}),
                  level({"type": "ROLE_IN_COMPANY", "role_id": firm.role("Finance")}))
    memo = firm.submitted(writer=writer)
    done(manager, memo)
    assert [t["assignee"]["full_name"] for t in firm.instance(memo)["waiting_for"]] == ["Fin"]
    done(finance, memo)
    assert firm.status(memo) == "APPROVED"


def test_failing_module_hook_undoes_the_approval(firm):
    boss = firm.person("Boss", (APPROVER, "project", "Approver"))
    firm.workflow(level(user(boss)))
    memo = firm.submitted()
    FAILING.add(memo["id"])
    assert act(boss, memo, "approve").status_code == 500
    FAILING.clear()
    assert firm.status(memo) == "PENDING_APPROVAL"
    done(boss, memo)
    assert firm.status(memo) == "APPROVED"


def test_cancelling_ends_the_approval(firm):
    boss = firm.person("Boss", (APPROVER, "project", "Approver"))
    firm.workflow(level(user(boss)))
    memo = firm.submitted()
    task = tasks(boss, memo)[0]
    firm.writer.ok("POST", f"memos/{memo['id']}/cancel")
    assert boss.ok("GET", "approvals/inbox") == []
    assert act(boss, memo, "approve", task=task).json["error"]["code"] == "TASK_CLOSED"
    assert firm.cycles(memo)[0]["status"] == "CANCELLED"
    assert firm.status(memo) == "CANCELLED"
