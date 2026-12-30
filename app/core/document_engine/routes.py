"""Reading documents of every type. Creating and changing them belongs to the
module that owns the type."""
from flask import g, send_file
from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, data_of, page_of
from app.core.document_engine import service
from app.core.document_engine.schemas import (
    AttachmentInput, AttachmentOutput, DocumentDetail, DocumentOutput, DocumentQuery,
    DocumentTypeOutput, EventOutput, EventQuery, RevisionDetail, RevisionOutput,
    RevisionQuery, TimelineEntry,
)
from app.core.tenant_management.context import require_company

blp = Blueprint("documents", __name__, url_prefix="/api/documents",
                description="Business documents of every type the user may view")


@blp.get("")
@require_company
@blp.arguments(DocumentQuery, location="query")
@blp.response(200, page_of(DocumentOutput))
def list_documents(query):
    return service.list_documents(g.tenant, query)


@blp.get("/types")
@require_company
@blp.response(200, data_of(DocumentTypeOutput, many=True))
def list_types():
    """For filters, and for choosing what a workflow is about."""
    return {"data": service.list_types()}


@blp.get("/<uuid:document_id>")
@require_company
@blp.response(200, data_of(DocumentDetail))
def get_document(document_id):
    return {"data": service.get_document(g.tenant, document_id)}


@blp.get("/<uuid:document_id>/history")
@require_company
@blp.arguments(EventQuery, location="query")
@blp.response(200, page_of(TimelineEntry))
def history(query, document_id):
    """The timeline, oldest first."""
    return service.list_events(g.tenant, document_id, query)


@blp.get("/<uuid:document_id>/events")
@require_company
@blp.arguments(EventQuery, location="query")
@blp.response(200, page_of(EventOutput))
def events(query, document_id):
    """The same history with every technical detail."""
    return service.list_events(g.tenant, document_id, query)


@blp.get("/<uuid:document_id>/revisions")
@require_company
@blp.arguments(RevisionQuery, location="query")
@blp.response(200, page_of(RevisionOutput))
def revisions(query, document_id):
    """Newest first."""
    return service.list_revisions(g.tenant, document_id, query)


@blp.get("/<uuid:document_id>/revisions/<int(min=1, max=1000000):revision_no>")
@require_company
@blp.response(200, data_of(RevisionDetail))
def revision(document_id, revision_no):
    """The full content at that time, and what changed from the one before."""
    return {"data": service.get_revision(g.tenant, document_id, revision_no)}


@blp.get("/<uuid:document_id>/attachments")
@require_company
@blp.response(200, data_of(AttachmentOutput, many=True))
def attachments(document_id):
    return {"data": service.list_attachments(g.tenant, document_id)}


@blp.post("/<uuid:document_id>/attachments")
@require_company
@blp.arguments(AttachmentInput, location="files")
@blp.response(201, data_of(AttachmentOutput))
def add_attachment(files, document_id):
    """Send the file as multipart/form-data in the field 'file'."""
    return {"data": service.add_attachment(g.tenant, document_id, files["file"])}


@blp.get("/<uuid:document_id>/attachments/<uuid:attachment_id>")
@require_company
@blp.response(200, {"type": "string", "format": "binary"},
              content_type="application/octet-stream")
def download_attachment(document_id, attachment_id):
    attachment, file = service.open_attachment(g.tenant, document_id, attachment_id)
    response = send_file(file, mimetype=attachment.content_type, as_attachment=True,
                         download_name=attachment.file_name, max_age=0)
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response.headers["Cache-Control"] = "no-store"
    return response


@blp.delete("/<uuid:document_id>/attachments/<uuid:attachment_id>")
@require_company
@blp.response(200, data_of(Done))
def remove_attachment(document_id, attachment_id):
    service.remove_attachment(g.tenant, document_id, attachment_id)
    return DONE
