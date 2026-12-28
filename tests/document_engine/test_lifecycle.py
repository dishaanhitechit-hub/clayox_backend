import re
import threading
from datetime import date

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.numbering_engine import financial_year, is_valid_format
from app.extensions import db
from app.models.document import Document
from app.models.document_event import DocumentEvent
from app.models.outbox_event import OutboxEvent
from tests.document_engine.conftest import new_letter
from tests.helpers import company


def move(caller, letter, status, remarks=None):
    return caller("POST", f"letters/{letter['id']}/move", {"status": status, "remarks": remarks})


def events(caller, letter):
    return [e["event_type"] for e in caller.ok("GET", f"documents/{letter['id']}/history")]


def test_every_save_is_kept(firm, letter):
    path = f"letters/{letter['id']}"
    assert (letter["revision"], letter["status"]) == (1, "DRAFT")
    content = letter["content"]
    content["items"][0]["quantity"] = "100"
    content["items"][1] = {"id": "c", "name": "Steel", "quantity": "1"}
    content["total"] = "25.50"
    second = firm.writer.ok("PUT", path, {"content": content,
                                          "row_version": letter["row_version"]})
    assert second["revision"] == 2
    # Nothing changed: an event, but no new revision.
    third = firm.writer.ok("PUT", path, {"content": content,
                                         "row_version": second["row_version"]})
    assert third["revision"] == 2
    assert third["row_version"] > second["row_version"]
    assert events(firm.reader, letter) == [
        "DOCUMENT_CREATED", "DRAFT_SAVED", "DOCUMENT_REVISION_CREATED", "DRAFT_SAVED"]

    base = f"documents/{letter['id']}"
    detail = firm.reader.ok("GET", f"{base}/revisions/2")
    changes = {c["path"]: (c["before"], c["after"]) for c in detail["changes"]}
    assert changes["items[1].quantity"] == ("80", "100")
    assert changes["items[2]"] in [
        (None, {"id": "c", "name": "Steel", "quantity": "1"}),
        ({"id": "b", "name": "Sand", "quantity": "5"}, None)]
    assert firm.reader.ok("GET", f"{base}/revisions/1")["snapshot"]["items"][0]["quantity"] == "80"
    assert [r["revision_no"] for r in firm.reader.ok("GET", f"{base}/revisions")] == [2, 1]
    assert firm.reader("GET", f"{base}/revisions/9").status_code == 404
    document = firm.reader.ok("GET", base)
    assert (document["amount"], document["title"]) == ("25.50", "Hello")


def test_secret_fields_are_hidden_but_changes_are_noticed(firm, letter):
    content = letter["content"] | {"pin": "9999"}
    saved = firm.writer.ok("PUT", f"letters/{letter['id']}",
                           {"content": content, "row_version": letter["row_version"]})
    assert saved["revision"] == 2
    reply = firm.reader("GET", f"documents/{letter['id']}/revisions/2")
    assert [c["path"] for c in reply.json["data"]["changes"]] == ["pin"]
    assert "9999" not in reply.text and "1234" not in reply.text


def test_old_version_cannot_overwrite(firm, letter):
    body = {"content": letter["content"] | {"subject": "A"}, "row_version": letter["row_version"]}
    assert firm.writer("PUT", f"letters/{letter['id']}", body).status_code == 200
    body["content"]["subject"] = "B"
    assert firm.writer("PUT", f"letters/{letter['id']}", body).status_code == 409


def test_simultaneous_saves_keep_only_one(firm, letter):
    statuses, start = [], threading.Barrier(4)

    def save(number):
        start.wait()
        content = letter["content"] | {"subject": f"S{number}"}
        statuses.append(firm.writer("PUT", f"letters/{letter['id']}", {
            "content": content, "row_version": letter["row_version"]}).status_code)

    threads = [threading.Thread(target=save, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == [200, 409, 409, 409]
    assert firm.reader.ok("GET", f"documents/{letter['id']}")["current_revision"] == 2


def test_full_life(firm, letter):
    writer = firm.writer
    assert move(writer, letter, "SUBMITTED").status_code == 200
    locked = writer("PUT", f"letters/{letter['id']}",
                    {"content": letter["content"], "row_version": 99})
    assert locked.status_code == 409
    version = writer.ok("GET", f"documents/{letter['id']}")["row_version"]
    locked = writer("PUT", f"letters/{letter['id']}",
                    {"content": letter["content"], "row_version": version})
    assert locked.json["error"]["code"] == "DOCUMENT_LOCKED"
    assert move(writer, letter, "PENDING_APPROVAL").status_code == 200
    assert move(writer, letter, "RETURNED").json["error"]["fields"]["remarks"]
    assert move(writer, letter, "RETURNED", "Reduce it").status_code == 200
    version = writer.ok("GET", f"documents/{letter['id']}")["row_version"]
    writer.ok("PUT", f"letters/{letter['id']}", {
        "content": letter["content"] | {"total": "9"}, "row_version": version})
    for status in ("SUBMITTED", "PENDING_APPROVAL", "PARTIALLY_APPROVED", "APPROVED", "POSTED"):
        assert move(writer, letter, status).status_code == 200, status
    assert events(writer, letter) == [
        "DOCUMENT_CREATED", "DOCUMENT_SUBMITTED", "APPROVAL_STARTED", "DOCUMENT_RETURNED",
        "DOCUMENT_UPDATED", "DOCUMENT_REVISION_CREATED", "DOCUMENT_RESUBMITTED",
        "APPROVAL_STARTED", "DOCUMENT_APPROVED", "DOCUMENT_APPROVED", "DOCUMENT_UPDATED"]
    row = writer.ok("GET", f"documents/{letter['id']}/events?event_type=DOCUMENT_RETURNED")[0]
    assert (row["previous_status"], row["new_status"]) == ("PENDING_APPROVAL", "RETURNED")
    assert row["remarks"] == "Reduce it" and row["actor"]["id"] == writer.id
    assert row["correlation_id"] and row["revision_no"] == 1


@pytest.mark.parametrize("path, wrong", [
    ((), "APPROVED"), ((), "PENDING_APPROVAL"), ((), "POSTED"), ((), "NONSENSE"),
    (("SUBMITTED",), "DRAFT"), (("CANCELLED",), "SUBMITTED"),
    (("SUBMITTED", "PENDING_APPROVAL", "REJECTED"), "SUBMITTED"),
])
def test_statuses_cannot_be_skipped(firm, letter, path, wrong):
    for status in path:
        assert move(firm.writer, letter, status, "reason").status_code == 200
    assert move(firm.writer, letter, wrong, "x").json["error"]["code"] == "STATUS_NOT_ALLOWED"


def test_failure_in_the_module_leaves_nothing_behind(letters, firm):
    before = new_letter(firm)
    with letters.app_context():
        count = db.session.scalar(select(func.count()).select_from(Document))
    crash = {"project_id": firm.project["id"], "content": {"subject": "x"}, "crash": True}
    assert firm.writer("POST", "letters", crash).status_code == 500
    with letters.app_context():
        assert db.session.scalar(select(func.count()).select_from(Document)) == count
    # The number was given back too.
    assert int(new_letter(firm)["number"][-4:]) == int(before["number"][-4:]) + 1


def test_status_change_is_published_with_the_transaction(letters, firm, letter):
    move(firm.writer, letter, "SUBMITTED")
    with letters.app_context():
        row = db.session.scalar(select(OutboxEvent).where(
            OutboxEvent.payload["document_id"].astext == letter["id"]))
        assert row.event_type == "document.document_submitted"


def test_parallel_numbers_are_unique_and_without_gaps(letters, root):
    firm = company(letters, root)
    from tests.helpers import give_roles
    firm.admin.ok("POST", f"projects/{firm.project['id']}/members", {"user_id": firm.user.id})
    give_roles(firm.admin, firm.user.id, (["letters.create"], firm.project["id"]))
    firm.writer = type(firm.admin)(letters, firm.user.email)
    numbers = []

    def work():
        for _ in range(5):
            numbers.append(new_letter(firm)["number"])

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(int(n[-4:]) for n in numbers) == list(range(1, 21))
    assert re.fullmatch(rf"LTR/{firm.project['code']}/\d\d-\d\d/\d{{4}}", numbers[0])


def test_number_format_setting(firm):
    path = f"companies/{firm.id}/settings"
    settings = firm.admin.ok("GET", path)
    old_app = {k: v for k, v in settings.items() if k != "document_number_format"}
    settings = firm.admin.ok("PUT", path, old_app)  # apps without the new field still work
    assert settings["document_number_format"] == "{TYPE}/{PROJECT}/{FY}/{SEQ}"
    bad = settings | {"document_number_format": "{TYPE}/{SEQ}"}
    assert firm.admin("PUT", path, bad).status_code == 422
    settings = firm.admin.ok("PUT", path, settings | {
        "document_number_format": "{PROJECT}-{TYPE}-{FY}-{SEQ}"})
    assert new_letter(firm)["number"].startswith(f"{firm.project['code']}-LTR-")
    firm.admin.ok("PUT", path, settings | {
        "document_number_format": "{TYPE}/{PROJECT}/{FY}/{SEQ}"})


def test_financial_year_and_format_rules():
    assert financial_year(date(2027, 3, 31), 4) == "26-27"
    assert financial_year(date(2027, 4, 1), 4) == "27-28"
    assert financial_year(date(2100, 1, 1), 4) == "99-00"
    assert financial_year(date(2027, 12, 31), 1) == "27"
    for bad in ("{TYPE}{PROJECT}/{FY}/{SEQ}", "{TYPE}/{TYPE}/{FY}/{SEQ}", "{TYPE.x}/{PROJECT}",
                "{TYPE}/{PROJECT}/{FY}/{SEQ}/", ""):
        assert not is_valid_format(bad), bad


@pytest.mark.parametrize("table", ["document_revisions", "document_events"])
@pytest.mark.parametrize("change", ["UPDATE {} SET revision_no = 1", "DELETE FROM {}"])
def test_history_cannot_be_changed(letters, letter, owner_engine, table, change):
    with letters.app_context(), pytest.raises(DBAPIError, match="permission denied"):
        db.session.execute(text(change.format(table)))
    with owner_engine.connect() as connection:
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text(change.format(table)))


def test_event_order_and_filter(letters, firm, letter):
    move(firm.writer, letter, "SUBMITTED")
    by_reader = firm.writer.ok("GET",
                               f"documents/{letter['id']}/history?user_id={firm.reader.id}")
    assert by_reader == []
    with letters.app_context():
        times = db.session.scalars(select(DocumentEvent.occurred_at).order_by(DocumentEvent.id)
                                   .where(DocumentEvent.document_id == letter["id"])).all()
    assert times == sorted(times)
