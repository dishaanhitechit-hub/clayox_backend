"""Who may decide, questions, hand-overs, cover while away, simultaneous clicks."""
import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.extensions import db
from tests.approval_engine.conftest import (
    APPROVER, HOOKS, WRITER, Firm, act, done, level, role_in_project, tasks, user,
)
from tests.helpers import Caller


@pytest.fixture
def desk(firm):
    """One level, one approver."""
    firm.boss = firm.person("Boss", (APPROVER, "project", "Approver"))
    firm.colleague = firm.person("Colleague", (APPROVER, "project", "Approver"))
    firm.workflow(level(user(firm.boss), name="Boss", sla_hours=24))
    return firm


def code(response):
    return response.json["error"]["code"]


def test_knowing_the_id_is_not_enough(desk, root_here, memos):
    memo = desk.submitted()
    task = tasks(desk.boss, memo)[0]
    outsider = Firm(memos, root_here)
    for caller in (desk.colleague, outsider.admin, outsider.writer):
        for action in ("approve", "reject", "return", "clarification"):
            assert act(caller, memo, action, task=task).status_code == 404
        assert caller("GET", f"approvals/tasks/{task['id']}").status_code == 404
    # The writer and the admin may see the task, but not decide.
    for caller in (desk.writer, desk.admin):
        assert act(caller, memo, "approve", task=task).status_code == 403
        assert caller.ok("GET", f"approvals/tasks/{task['id']}")["id"] == task["id"]
    assert act(desk.root, memo, "approve", task=task).status_code == 404
    assert outsider.admin("GET", f"approvals/history?document_id={memo['id']}").status_code == 404
    instance = desk.instance(memo)["id"]
    assert outsider.admin("POST", f"approvals/instances/{instance}/retry", {}).status_code == 404
    assert outsider.admin("POST", f"approvals/tasks/{task['id']}/reassign", {
        "user_id": outsider.writer.id, "remarks": "x"}).status_code == 404
    assert desk.status(memo) == "PENDING_APPROVAL"


def test_inbox_entry(desk):
    memo = desk.submitted("250.00")
    row, = desk.boss.ok("GET", "approvals/inbox")
    assert row["document"]["id"] == memo["id"]
    assert (row["document"]["title"], row["document"]["amount"]) == ("Cement", "250.00")
    assert (row["level_no"], row["level_name"], row["level_count"]) == (1, "Boss", 1)
    assert row["available_actions"] == ["approve", "reject", "return", "clarification",
                                        "delegate"]
    assert row["requester"]["id"] == desk.writer.id and row["due_at"] > row["assigned_at"]
    done(desk.boss, memo)
    assert desk.boss.ok("GET", "approvals/inbox") == []


def test_rights_are_checked_again_at_the_decision(desk):
    memo = desk.submitted()
    desk.give(desk.boss, (["memos.view"], "project", "Reader"))
    assert act(desk.boss, memo, "approve").status_code == 403
    assert tasks(desk.boss, memo)[0]["available_actions"] == []
    desk.give(desk.boss, (["memos.view", "memos.approve"], "project", "Approve only"))
    assert act(desk.boss, memo, "reject").status_code == 403  # a right of its own
    assert "reject" not in tasks(desk.boss, memo)[0]["available_actions"]
    done(desk.boss, memo)


def test_deactivated_approver_is_locked_out_and_replaced(desk):
    memo = desk.submitted()
    task = tasks(desk.boss, memo)[0]
    desk.admin.ok("POST", f"users/{desk.boss.id}/deactivate")
    assert act(desk.boss, memo, "approve", task=task).status_code == 404
    path = f"approvals/tasks/{task['id']}/reassign"
    assert desk.colleague("POST", path, {"user_id": desk.colleague.id, "remarks": "me"}
                          ).status_code == 403
    for bad in (desk.writer, desk.boss, desk.admin):
        assert desk.admin("POST", path, {"user_id": bad.id, "remarks": "x"}).status_code == 422
    new = desk.admin.ok("POST", path, {"user_id": desk.colleague.id, "remarks": "Boss left"})
    assert new["assignee"]["id"] == desk.colleague.id and new["on_behalf_of"] is None
    # The admin manages approvals but may not read this document's content.
    assert new["document"]["amount"] is None and new["document"]["title"] is None
    assert code(desk.admin("POST", path, {"user_id": desk.colleague.id, "remarks": "x"})
                ) == "TASK_CLOSED"
    done(desk.colleague, memo)
    assert desk.status(memo) == "APPROVED"
    assert "APPROVAL_REASSIGNED" in desk.events(memo)


def test_only_the_revision_that_was_read_can_be_approved(desk):
    memo = desk.submitted()
    assert code(act(desk.boss, memo, "approve", revision=9)) == "REVISION_CHANGED"
    # A decision left open in a tab from before the return no longer counts.
    old = tasks(desk.boss, memo)[0]
    done(desk.boss, memo, "return")
    desk.edit(memo, total="999")
    desk.submit(memo)
    assert code(act(desk.boss, memo, "approve", task=old)) == "TASK_CLOSED"
    assert desk.status(memo) == "PENDING_APPROVAL"


def test_repeating_a_decision_is_safe(desk):
    memo = desk.submitted()
    task = tasks(desk.boss, memo)[0]
    first = done(desk.boss, memo, task=task)
    assert done(desk.boss, memo, task=task)["acted_at"] == first["acted_at"]
    assert HOOKS.count(("approved", memo["id"])) == 1
    assert code(act(desk.boss, memo, "reject", task=task)) == "TASK_CLOSED"


def test_status_cannot_be_sent(desk):
    memo = desk.submitted()
    task = tasks(desk.boss, memo)[0]
    sent = desk.boss("POST", f"approvals/tasks/{task['id']}/approve",
                     {"revision_no": 1, "status": "APPROVED"})
    assert sent.status_code == 422


def test_required_remarks(firm):
    boss = firm.person("Boss", (APPROVER, "project", "Approver"))
    firm.workflow(level(user(boss), remarks_required=True))
    memo = firm.submitted()
    assert act(boss, memo, "approve", remarks=None).json["error"]["fields"]["remarks"]
    done(boss, memo, remarks="Checked")


def test_question_and_answer(desk):
    memo = desk.submitted()
    task = done(desk.boss, memo, "clarification", remarks="Why so much?")
    assert task["status"] == "WAITING_REPLY"
    assert task["available_actions"] == ["reject", "return"]
    assert desk.boss.ok("GET", "approvals/inbox") == []
    assert code(act(desk.boss, memo, "approve", task=task)) == "WAITING_FOR_REPLY"
    question, = desk.writer.ok("GET", "approvals/inbox")
    assert question["question"] == "Why so much?"
    assert question["available_actions"] == ["clarification-reply"]
    path = f"approvals/tasks/{task['id']}/clarification-reply"
    assert desk.boss("POST", path, {"remarks": "x"}).status_code == 403
    assert desk.colleague("POST", path, {"remarks": "x"}).status_code == 404
    desk.writer.ok("POST", path, {"remarks": "Two floors"})
    assert code(desk.writer("POST", path, {"remarks": "Three floors"})) == "TASK_CLOSED"
    assert desk.writer.ok("GET", "approvals/inbox") == []
    assert tasks(desk.boss, memo)[0]["answer"] == "Two floors"
    done(desk.boss, memo)
    assert desk.events(memo)[-3:] == [
        "CLARIFICATION_REQUESTED", "CLARIFICATION_ANSWERED", "DOCUMENT_APPROVED"]


def test_passing_a_task_to_a_colleague(desk):
    memo = desk.submitted()
    for bad in (desk.boss, desk.writer, desk.admin):
        assert act(desk.boss, memo, "delegate", user_id=bad.id).status_code == 422
    given = done(desk.boss, memo, "delegate", remarks="On site", user_id=desk.colleague.id)
    assert given["status"] == "DELEGATED"
    assert tasks(desk.boss, memo) == []
    entry, = desk.colleague.ok("GET", "approvals/inbox")
    assert entry["on_behalf_of"]["id"] == desk.boss.id and entry["due_at"] == given["due_at"]
    done(desk.colleague, memo)
    assert desk.status(memo) == "APPROVED"
    approved = [e for e in desk.cycles(memo)[0]["entries"] if e["action"] == "APPROVED"][0]
    assert approved["actor"]["id"] == desk.colleague.id
    assert approved["on_behalf_of"]["id"] == desk.boss.id


def names(caller, path):
    return [person["full_name"] for person in caller.ok("GET", path)]


def test_choosing_a_colleague_without_seeing_all_users(desk, memos, root_here):
    desk.person("Reader", (["memos.view"], "project", "Reader"))
    gone = desk.person("Gone", (APPROVER, "project", "Approver"))
    desk.admin.ok("POST", f"users/{gone.id}/deactivate")
    memo = desk.submitted()
    path = f"approvals/tasks/{tasks(desk.boss, memo)[0]['id']}/candidates"
    assert desk.boss("GET", "users").status_code == 403
    # Not the writer, the reader, the deactivated person, or the approver themselves.
    assert names(desk.boss, path) == names(desk.admin, path) == ["Colleague"]
    assert names(desk.boss, f"{path}?q=zzz") == []
    assert set(desk.boss.ok("GET", path)[0]) == {"id", "full_name", "job_title",
                                                 "department_name"}  # no email or phone
    for caller in (desk.writer, desk.colleague, Firm(memos, root_here).admin):
        assert caller("GET", path).status_code == 404
    done(desk.boss, memo, "delegate", user_id=desk.boss.ok("GET", path)[0]["id"])
    assert names(desk.admin, path) == []  # this task is finished

    assert "Colleague" in names(desk.boss, "approvals/colleagues")
    assert "Boss" not in names(desk.boss, "approvals/colleagues")
    assert desk.writer("GET", "approvals/colleagues").status_code == 403  # approves nothing


def test_a_document_page_shows_the_question_to_its_writer(desk):
    memo = desk.submitted()
    done(desk.boss, memo, "clarification", remarks="Why?")
    task, = desk.writer.ok("GET", f"approvals/tasks?document_id={memo['id']}")
    assert task["available_actions"] == ["clarification-reply"]
    assert desk.colleague.ok("GET", f"approvals/tasks?document_id={memo['id']}") == []
    assert desk.writer.ok("GET", "approvals/tasks") == []


def test_a_level_can_forbid_passing_on(firm):
    one, two = (firm.person(n, (APPROVER, "project", "Approver")) for n in ("One", "Two"))
    firm.workflow(level(user(one), allow_delegation=False))
    memo = firm.submitted()
    assert "delegate" not in tasks(one, memo)[0]["available_actions"]
    assert code(act(one, memo, "delegate", user_id=two.id)) == "DELEGATION_NOT_ALLOWED"


def test_passing_on_cannot_reduce_the_number_of_people(firm):
    one, two = (firm.person(n, (APPROVER, "project", "Approver")) for n in ("One", "Two"))
    firm.workflow(level(user(one), user(two)))
    memo = firm.submitted()
    assert act(one, memo, "delegate", user_id=two.id).status_code == 422
    done(two, memo)
    assert act(one, memo, "delegate", user_id=two.id).status_code == 422


def away(caller, colleague, start=0, end=5, **fields):
    today = date.today()
    return caller("POST", "approvals/delegations", {
        "delegate_user_id": colleague.id, "starts_on": str(today + timedelta(start)),
        "ends_on": str(today + timedelta(end))} | fields)


def test_cover_while_away(desk):
    assert away(desk.boss, desk.boss).status_code == 422
    assert away(desk.boss, desk.colleague, start=-9, end=-3).status_code == 422
    created = away(desk.boss, desk.colleague, reason="Leave")
    assert created.status_code == 201, created.json
    assert code(away(desk.boss, desk.writer, start=5, end=9)) == "DELEGATION_OVERLAP"
    assert away(desk.boss, desk.writer, start=6, end=9).status_code == 201
    memo = desk.submitted()
    task, = tasks(desk.colleague, memo)
    assert task["on_behalf_of"]["id"] == desk.boss.id and not tasks(desk.boss, memo)

    path = f"approvals/delegations/{created.json['data']['id']}"
    assert desk.writer("DELETE", path).status_code == 404
    assert desk.colleague("DELETE", path).status_code == 403
    assert len(desk.boss.ok("GET", "approvals/delegations")) == 2
    assert len(desk.colleague.ok("GET", "approvals/delegations?current=true")) == 1
    assert desk.colleague("GET", "approvals/delegations?everyone=true").status_code == 403
    assert len(desk.admin.ok("GET", "approvals/delegations?everyone=true")) == 2
    desk.boss.ok("DELETE", path)
    assert desk.colleague.ok("GET", "approvals/delegations?current=true") == []
    assert tasks(desk.boss, desk.submitted())


def test_cover_never_goes_to_the_wrong_person(desk):
    # To the requester, who then could approve their own memo.
    writer = desk.person("Writing approver", (WRITER + APPROVER, "project", "Both"))
    away(desk.boss, writer)
    memo = desk.submitted(writer=writer)
    assert tasks(desk.boss, memo) and not tasks(writer, memo)
    # For another project or document type.
    other = desk.root.ok("POST", "projects", {"code": "ELSE", "name": "Else"},
                         company_id=desk.id)
    assert away(desk.colleague, desk.boss, project_id=other["id"]).status_code == 201
    assert away(desk.colleague, desk.boss, doc_type="NOTHING").status_code == 422
    desk.workflow(level(user(desk.colleague)), project_id=desk.project["id"])
    assert tasks(desk.colleague, desk.submitted())


def test_inbox_covers_all_companies(memos, root_here, desk):
    second = Firm(memos, root_here)
    root_here.ok("POST", "users", {"email": desk.boss.email, "full_name": "x"},
                 company_id=second.id)
    boss = Caller(memos, desk.boss.email)
    boss.id, boss.name = desk.boss.id, "Boss"
    second.join(boss)
    second.give(boss, (APPROVER, "project", "Approver"))
    second.workflow(level(user(boss)))
    here, there = desk.submitted(), second.submitted()
    inbox = {row["document"]["id"]: row for row in boss.ok("GET", "approvals/inbox")}
    assert set(inbox) == {here["id"], there["id"]}
    assert inbox[there["id"]]["document"]["company_id"] == second.id
    # Even while another company is selected, the task's own company counts.
    boss.company_id = desk.id
    done(boss, there, task=inbox[there["id"]])
    assert second.status(there) == "APPROVED"
    second.admin.ok("POST", f"users/{boss.id}/deactivate")
    second.submitted()
    assert [row["document"]["id"] for row in boss.ok("GET", "approvals/inbox")] == [here["id"]]


def at_once(*calls):
    start, replies = threading.Barrier(len(calls)), [None] * len(calls)

    def run(number, call):
        start.wait()
        replies[number] = call()

    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return replies


def test_simultaneous_decisions(firm):
    people = [firm.person(n, (APPROVER, "project", "Finance")) for n in ("A", "B", "C")]
    firm.workflow(level(role_in_project(firm, "Finance")))
    for _ in range(3):
        memo = firm.submitted()
        jobs = [(person, tasks(person, memo)[0]) for person in people]
        actions = ("approve", "reject", "approve")
        replies = at_once(*(
            lambda person=person, task=task, action=action: act(person, memo, action, task=task)
            for (person, task), action in zip(jobs, actions)))
        assert sorted(reply.status_code for reply in replies) == [200, 409, 409]
        assert firm.status(memo) in ("APPROVED", "REJECTED")
        assert len([hook for hook in HOOKS if hook[1] == memo["id"]]) == 1


def test_simultaneous_parallel_approvals_all_count(firm):
    people = [firm.person(n, (APPROVER, "project", "Approver")) for n in ("A", "B", "C")]
    firm.workflow(level(*map(user, people)), level(user(people[0])))
    for _ in range(3):
        memo = firm.submitted()
        jobs = [(person, tasks(person, memo)[0]) for person in people]
        # Everyone clicks twice.
        replies = at_once(*(lambda person=person, task=task: act(person, memo, "approve",
                                                                 task=task)
                            for person, task in jobs * 2))
        assert [reply.status_code for reply in replies] == [200] * 6
        assert firm.status(memo) == "PARTIALLY_APPROVED"
        assert len(tasks(people[0], memo)) == 1  # level 2 started once
        done(people[0], memo)
        assert firm.status(memo) == "APPROVED"


def test_double_submit_starts_one_approval(desk):
    memo = desk.memo()
    body = {"row_version": memo["row_version"]}
    replies = at_once(*[lambda: desk.writer("POST", f"memos/{memo['id']}/submit", body)] * 3)
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409]
    assert len(desk.cycles(memo)) == 1


@pytest.mark.parametrize("change", ["UPDATE {} SET remarks = 'x'", "DELETE FROM {}"])
def test_approval_history_cannot_be_changed(memos, desk, owner_engine, change):
    desk.submitted()
    with memos.app_context(), pytest.raises(DBAPIError, match="permission denied"):
        db.session.execute(text(change.format("approval_history")))
    with owner_engine.connect() as connection, pytest.raises(DBAPIError, match="append-only"):
        connection.execute(text(change.format("approval_history")))
