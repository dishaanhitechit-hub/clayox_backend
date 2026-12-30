"""What modules may do with documents.

Nothing here commits, except the attachment functions used by the engine's own
routes. The module owns the transaction, so its data and the document's history
are saved together or not at all. Modules check permissions before calling.
"""
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from flask import g

from app.common.errors import Conflict, NotFound, ValidationError
from app.common.records import check_version, paginate
from app.core import file_management, numbering_engine
from app.core.authorization import allows, check_project
from app.core.document_engine import registry, repository, snapshots
from app.core.document_engine.statuses import (
    CANCELLED, DRAFT, EVENT_FOR_STATUS, REMARKS_REQUIRED, RETURNED, SUBMITTED,
    allowed_next,
)
from app.core.event_engine import publish
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.attachment import Attachment
from app.models.document import Document
from app.models.document_event import DocumentEvent
from app.models.document_revision import DocumentRevision

MAX_ATTACHMENTS = 20
MAX_LISTED_CHANGES = 20


# ---- for modules

def create(tenant: Tenant, type_code: str, project_id, build: Callable[[Document], None],
           department_id=None) -> Document:
    """Give a new document its ID, number and first revision.

    build(document) must add the module's own rows, using document.id as their key.
    """
    kind = registry.get(type_code)
    project = repository.project(tenant.company.id, project_id)
    if project is None:
        raise ValidationError(fields={"project_id": ["Not an active project."]})
    document = Document(
        id=uuid.uuid4(), company_id=tenant.company.id, project=project,
        department_id=department_id, doc_type=kind.code, module=kind.module,
        doc_number=numbering_engine.next_number(tenant.company, project, kind.number_prefix),
        status=DRAFT, current_revision=1, amount=0, currency=tenant.company.currency,
        created_by=tenant.user,
    )
    db.session.add(document)
    db.session.flush()
    build(document)
    db.session.flush()
    _add_revision(tenant, document, _summarise(kind, document), [])
    record_event(tenant, document, "DOCUMENT_CREATED", new_status=DRAFT)
    return document


def lock(tenant: Tenant, document_id, type_code: str | None = None) -> Document:
    """Start of every change: nobody else can change the document until commit."""
    db.session.flush()
    document = repository.lock(tenant.company.id, document_id)
    if document is None or (type_code and document.doc_type != type_code):
        raise NotFound
    return document


def save(tenant: Tenant, document: Document, row_version: int,
         apply: Callable[[Document], None]) -> Document:
    """Store edited content as a new revision. apply(document) changes the rows."""
    kind = registry.get(document.doc_type)
    document = lock(tenant, document.id)
    check_version(document, row_version)
    _check_editable(kind, document)
    apply(document)
    db.session.flush()

    snapshot = _summarise(kind, document)
    previous = repository.revision(document.id, document.current_revision)
    changes = snapshots.diff(previous.snapshot, snapshot)
    document.updated_at = datetime.now(UTC)  # every save is a new row_version
    record_event(tenant, document,
                 "DRAFT_SAVED" if document.status == DRAFT else "DOCUMENT_UPDATED")
    if changes:
        document.current_revision += 1
        _add_revision(tenant, document, snapshot, changes)
        record_event(tenant, document, "DOCUMENT_REVISION_CREATED", details={
            "changed": [change["path"] for change in changes[:MAX_LISTED_CHANGES]],
            "change_count": len(changes),
        })
    return document


def transition(tenant: Tenant, document: Document, status: str, *, remarks: str | None = None,
               event_type: str | None = None, details: dict | None = None) -> Document:
    """The only way to change a status."""
    kind = registry.get(document.doc_type)
    document = lock(tenant, document.id)
    previous = document.status
    if status not in allowed_next(kind, previous):
        raise Conflict(
            f"A document with status {_words(previous)} cannot become {_words(status)}.",
            code="STATUS_NOT_ALLOWED",
        )
    if status in REMARKS_REQUIRED and not (remarks and remarks.strip()):
        raise ValidationError(fields={"remarks": ["A reason is required."]})
    if event_type is None:
        event_type = EVENT_FOR_STATUS.get(status, "DOCUMENT_UPDATED")
        if previous == RETURNED and status == SUBMITTED:
            event_type = "DOCUMENT_RESUBMITTED"
    document.status = status
    record_event(tenant, document, event_type, previous_status=previous, new_status=status,
                 remarks=remarks, details=details)
    # Other parts of the system, such as notifications, react after commit.
    publish(f"document.{event_type.lower()}", {
        "document_id": str(document.id), "doc_type": document.doc_type,
        "revision_no": document.current_revision, "status": status,
        "actor_id": str(tenant.user.id),
    }, company_id=document.company_id)
    db.session.flush()
    for listener in registry.status_listeners():
        listener(tenant, document)
    return document


def record_event(tenant: Tenant, document: Document, event_type: str, *,
                 previous_status=None, new_status=None, remarks=None,
                 details: dict | None = None) -> DocumentEvent:
    event = DocumentEvent(
        company_id=document.company_id, project_id=document.project_id,
        document_id=document.id, doc_type=document.doc_type,
        revision_no=document.current_revision, event_type=event_type,
        actor_id=tenant.user.id, previous_status=previous_status, new_status=new_status,
        remarks=remarks, details=details or {}, correlation_id=g.get("correlation_id"),
    )
    db.session.add(event)
    db.session.flush()  # keeps the order of events
    return event


def available_actions(tenant: Tenant, document: Document) -> list[str]:
    """What this user can do now, so web and mobile show the same buttons."""
    kind = registry.get(document.doc_type)
    editable = document.status in kind.editable_statuses
    following = allowed_next(kind, document.status)
    candidates = [
        ("edit", "edit", editable),
        ("submit", "submit", document.status == DRAFT),
        ("resubmit", "submit", document.status == RETURNED),
        ("cancel", "cancel", CANCELLED in following),
    ]
    actions = [name for name, permission, possible in candidates
               if possible and allows(tenant, kind.module, permission, document.project_id)]
    return actions + kind.extra_actions(tenant, document)


def changed_significantly(document: Document, since_revision: int, since: datetime) -> bool:
    """Did anything the approvers decided about change after that revision?

    Files count too: they are part of what was approved.
    """
    if repository.files_changed(document.id, since):
        return True
    if document.current_revision == since_revision:
        return False
    fields = registry.get(document.doc_type).significant_fields
    changes = snapshots.diff(repository.revision(document.id, since_revision).snapshot,
                             repository.revision(document.id, document.current_revision).snapshot)
    return any(snapshots.touches(change["path"], fields) for change in changes)


# ---- for the engine's own routes

def list_types() -> list[registry.DocumentType]:
    return sorted(registry.all_types(), key=lambda kind: kind.label)



def list_documents(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant, query), query)


def get_document(tenant: Tenant, document_id) -> Document:
    document = repository.by_id(tenant, document_id)
    if document is None:
        raise NotFound
    return document


def list_events(tenant: Tenant, document_id, query: dict) -> dict:
    return paginate(repository.events(get_document(tenant, document_id).id, query), query)


def list_revisions(tenant: Tenant, document_id, query: dict) -> dict:
    return paginate(repository.revisions(get_document(tenant, document_id).id), query)


def get_revision(tenant: Tenant, document_id, revision_no: int) -> DocumentRevision:
    revision = repository.revision(get_document(tenant, document_id).id, revision_no)
    if revision is None:
        raise NotFound
    return revision


def list_attachments(tenant: Tenant, document_id) -> list[Attachment]:
    return repository.attachments(get_document(tenant, document_id).id)


def add_attachment(tenant: Tenant, document_id, upload) -> Attachment:
    document = _lock_for_editing(tenant, document_id)
    if repository.attachment_count(document.id) >= MAX_ATTACHMENTS:
        raise Conflict(f"A document can have at most {MAX_ATTACHMENTS} files.",
                       code="TOO_MANY_FILES")
    stored = file_management.store(upload, folder=str(document.company_id))
    try:
        attachment = Attachment(
            company_id=document.company_id, document_id=document.id,
            revision_no=document.current_revision, file_name=stored.name,
            content_type=stored.content_type, size=stored.size, sha256=stored.sha256,
            storage_key=stored.key, uploaded_by=tenant.user,
        )
        db.session.add(attachment)
        db.session.flush()
        record_event(tenant, document, "ATTACHMENT_ADDED", details={
            "attachment_id": str(attachment.id), "file_name": stored.name,
            "sha256": stored.sha256,
        })
        db.session.commit()
    except Exception:
        file_management.discard(stored.key)
        raise
    return attachment


def open_attachment(tenant: Tenant, document_id, attachment_id):
    attachment = _attachment(get_document(tenant, document_id), attachment_id)
    return attachment, file_management.open_file(attachment.storage_key)


def remove_attachment(tenant: Tenant, document_id, attachment_id) -> None:
    document = _lock_for_editing(tenant, document_id)
    attachment = _attachment(document, attachment_id)
    attachment.removed_at = datetime.now(UTC)
    attachment.removed_by_id = tenant.user.id
    record_event(tenant, document, "ATTACHMENT_REMOVED", details={
        "attachment_id": str(attachment.id), "file_name": attachment.file_name,
    })
    db.session.commit()


# ---- internal

def _attachment(document: Document, attachment_id) -> Attachment:
    attachment = repository.attachment(document.id, attachment_id)
    if attachment is None:
        raise NotFound
    return attachment


def _lock_for_editing(tenant: Tenant, document_id) -> Document:
    get_document(tenant, document_id)  # 404 unless the user may see it
    document = lock(tenant, document_id)
    kind = registry.get(document.doc_type)
    check_project(tenant, kind.module, "edit", document.project_id)
    _check_editable(kind, document)
    return document


def _check_editable(kind: registry.DocumentType, document: Document) -> None:
    if document.status not in kind.editable_statuses:
        raise Conflict(f"A document with status {_words(document.status)} cannot be edited.",
                       code="DOCUMENT_LOCKED")


def _summarise(kind: registry.DocumentType, document: Document) -> dict:
    """Refresh the amount and title used in lists, and build the snapshot."""
    document.amount = kind.amount(document)
    title = kind.title(document)
    document.title = title[:300] if title else None
    return snapshots.build(kind.snapshot(document), kind.masked_fields)


def _add_revision(tenant: Tenant, document: Document, snapshot: dict, changes: list) -> None:
    db.session.add(DocumentRevision(
        company_id=document.company_id, document_id=document.id,
        revision_no=document.current_revision, snapshot=snapshot, changes=changes,
        created_by_id=tenant.user.id,
    ))
    db.session.flush()


def _words(status: str) -> str:
    return status.replace("_", " ").title()
