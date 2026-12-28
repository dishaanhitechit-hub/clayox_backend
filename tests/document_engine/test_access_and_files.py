import io
import os
import zipfile

import pytest

from tests.document_engine.conftest import new_letter

PDF = b"%PDF-1.7 content"


def office(*names):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return buffer.getvalue()


def upload(caller, letter, content=PDF, name="quote.pdf"):
    return caller("POST", f"documents/{letter['id']}/attachments",
                  data={"file": (io.BytesIO(content), name)})


def stored_files(app):
    return sum(len(files) for _, _, files in os.walk(app.config["STORAGE_DIR"]))


def test_who_sees_a_document(firm, other, letter):
    path = f"documents/{letter['id']}"
    assert firm.reader("GET", path).status_code == 200
    assert firm.root("GET", path, company_id=firm.id).status_code == 200
    # No role in the project; the admin's position alone gives no business rights.
    for caller in (firm.stranger, firm.admin):
        for part in ("", "/history", "/events", "/revisions", "/revisions/1", "/attachments"):
            assert caller("GET", path + part).status_code == 404, part
        assert caller.ok("GET", "documents") == []
    assert other.admin("GET", path).status_code == 404


def test_list_filters(firm):
    letter = new_letter(firm, subject="Unusual 50% subject")
    found = firm.reader("GET", "documents?q=50%25&doc_type=LETTER&status=DRAFT").json
    assert [d["id"] for d in found["data"]] == [letter["id"]]
    assert found["data"][0]["created_by"]["id"] == firm.writer.id
    assert firm.reader.ok("GET", "documents?mine=true") == []
    assert letter["id"] in [d["id"] for d in firm.writer.ok("GET", "documents?mine=true")]


def test_available_actions_follow_rights_and_status(firm, letter):
    path = f"documents/{letter['id']}"
    assert firm.writer.ok("GET", path)["available_actions"] == ["edit", "submit"]
    assert firm.reader.ok("GET", path)["available_actions"] == []
    firm.writer.ok("POST", f"letters/{letter['id']}/move", {"status": "SUBMITTED"})
    assert firm.writer.ok("GET", path)["available_actions"] == []


def test_reader_cannot_create_or_edit(firm, letter):
    body = {"project_id": firm.project["id"], "content": letter["content"]}
    assert firm.reader("POST", "letters", body).status_code == 403
    body = {"content": letter["content"], "row_version": letter["row_version"]}
    assert firm.reader("PUT", f"letters/{letter['id']}", body).status_code == 403


def test_attachment_life(firm, letter):
    reply = upload(firm.writer, letter, name="../../etc/Rate ‮quote.pdf")
    assert reply.status_code == 201, reply.json
    file = reply.json["data"]
    assert (file["file_name"], file["size"]) == ("Rate quote.pdf", len(PDF))
    path = f"documents/{letter['id']}/attachments"
    download = firm.reader("GET", f"{path}/{file['id']}")
    assert download.data == PDF
    assert download.headers["Content-Disposition"].startswith("attachment")
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert firm.stranger("GET", f"{path}/{file['id']}").status_code == 404
    assert firm.reader("DELETE", f"{path}/{file['id']}").status_code == 403
    # An ID from another document does not work.
    second = new_letter(firm)
    assert firm.reader("GET", f"documents/{second['id']}/attachments/{file['id']}"
                       ).status_code == 404
    firm.writer.ok("DELETE", f"{path}/{file['id']}")
    assert firm.reader.ok("GET", path) == []
    assert firm.reader("GET", f"{path}/{file['id']}").status_code == 404
    history = firm.reader.ok("GET", f"documents/{letter['id']}/history")
    assert [e["event_type"] for e in history][-2:] == ["ATTACHMENT_ADDED", "ATTACHMENT_REMOVED"]


def test_files_are_locked_with_the_document(letters, firm, letter):
    file = upload(firm.writer, letter).json["data"]
    firm.writer.ok("POST", f"letters/{letter['id']}/move", {"status": "SUBMITTED"})
    before = stored_files(letters)
    assert upload(firm.writer, letter).json["error"]["code"] == "DOCUMENT_LOCKED"
    assert upload(firm.reader, letter).status_code == 403
    gone = firm.writer("DELETE", f"documents/{letter['id']}/attachments/{file['id']}")
    assert gone.status_code == 409
    assert stored_files(letters) == before


@pytest.mark.parametrize("content, name", [
    (b"", "a.pdf"), (b"MZ program", "a.pdf"), (b"<script>", "a.html"), (PDF, "a.exe"),
    (PDF, "pdf"), (PDF, ".pdf"), (b"\x00\x01", "a.txt"), (b"not a zip", "a.docx"),
    (office("[Content_Types].xml", "xl/workbook.xml"), "a.docx"),
    (office("[Content_Types].xml", "word/document.xml", "word/vbaProject.bin"), "a.docx"),
])
def test_unsafe_files_are_refused(letters, firm, letter, content, name):
    before = stored_files(letters)
    reply = upload(firm.writer, letter, content, name)
    assert reply.status_code == 422, reply.json
    assert reply.json["error"]["fields"]["file"]
    assert stored_files(letters) == before


@pytest.mark.parametrize("content, name", [
    (b"\x89PNG\r\n\x1a\n...", "a.PNG"), (b"\xff\xd8\xff\xe0", "a.jpg"),
    ("name,₹\n".encode(), "a.csv"),
    (office("[Content_Types].xml", "xl/workbook.xml"), "a.xlsx"),
])
def test_normal_files_are_accepted(firm, letter, content, name):
    assert upload(firm.writer, letter, content, name).status_code == 201


def test_missing_file_and_too_many(firm, letter, monkeypatch):
    assert firm.writer("POST", f"documents/{letter['id']}/attachments").status_code == 422
    monkeypatch.setattr("app.core.document_engine.service.MAX_ATTACHMENTS", 1)
    assert upload(firm.writer, letter).status_code == 201
    assert upload(firm.writer, letter).json["error"]["code"] == "TOO_MANY_FILES"


def test_file_is_removed_when_the_database_refuses(letters, firm, letter, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("database down")
    before = stored_files(letters)
    monkeypatch.setattr("app.core.document_engine.service.record_event", fail)
    assert upload(firm.writer, letter).status_code == 500
    assert stored_files(letters) == before
