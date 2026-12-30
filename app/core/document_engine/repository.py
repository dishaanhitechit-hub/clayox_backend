from sqlalchemy import and_, exists, false, func, or_, select
from sqlalchemy.orm import joinedload

from app.core.authorization import allowed_project_ids, allows_company_wide
from app.core.document_engine import registry
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.attachment import Attachment
from app.models.document import Document
from app.models.document_event import DocumentEvent
from app.models.document_revision import DocumentRevision
from app.models.project import Project


def visible(tenant: Tenant):
    """Documents of every type and project the user may view."""
    rules = []
    for kind in registry.all_types():
        rule = Document.doc_type == kind.code
        if not allows_company_wide(tenant, kind.module, "view"):
            projects = allowed_project_ids(tenant, kind.module, "view")
            rule = and_(rule, Document.project_id.in_(projects))
        rules.append(rule)
    return select(Document).where(
        Document.company_id == tenant.company.id, or_(false(), *rules)
    ).options(joinedload(Document.project), joinedload(Document.created_by))


def search(tenant: Tenant, query: dict):
    statement = visible(tenant).order_by(Document.created_at.desc(), Document.id)
    if query["q"]:
        statement = statement.where(or_(
            Document.doc_number.icontains(query["q"], autoescape=True),
            Document.title.icontains(query["q"], autoescape=True),
        ))
    for name in ("doc_type", "status", "project_id"):
        if query[name]:
            statement = statement.where(getattr(Document, name) == query[name])
    if query["mine"]:
        statement = statement.where(Document.created_by_id == tenant.user.id)
    return statement


def by_id(tenant: Tenant, document_id) -> Document | None:
    return db.session.scalar(visible(tenant).where(Document.id == document_id))


def lock(company_id, document_id) -> Document | None:
    return db.session.scalar(
        select(Document)
        .where(Document.company_id == company_id, Document.id == document_id)
        .with_for_update().execution_options(populate_existing=True)
    )


def project(company_id, project_id) -> Project | None:
    return db.session.scalar(select(Project).where(
        Project.company_id == company_id, Project.id == project_id, Project.is_active
    ))


def revisions(document_id):
    return (select(DocumentRevision).options(joinedload(DocumentRevision.created_by))
            .where(DocumentRevision.document_id == document_id)
            .order_by(DocumentRevision.revision_no.desc()))


def revision(document_id, revision_no: int) -> DocumentRevision | None:
    return db.session.scalar(
        revisions(document_id).where(DocumentRevision.revision_no == revision_no)
    )


def events(document_id, query: dict):
    statement = (select(DocumentEvent).options(joinedload(DocumentEvent.actor))
                 .where(DocumentEvent.document_id == document_id).order_by(DocumentEvent.id))
    if query["event_type"]:
        statement = statement.where(DocumentEvent.event_type == query["event_type"])
    if query["user_id"]:
        statement = statement.where(DocumentEvent.actor_id == query["user_id"])
    return statement


def _attachments(document_id):
    return (select(Attachment).options(joinedload(Attachment.uploaded_by))
            .where(Attachment.document_id == document_id, Attachment.removed_at.is_(None)))


def attachments(document_id) -> list[Attachment]:
    return db.session.scalars(
        _attachments(document_id).order_by(Attachment.created_at, Attachment.id)
    ).all()


def attachment(document_id, attachment_id) -> Attachment | None:
    return db.session.scalar(_attachments(document_id).where(Attachment.id == attachment_id))


def files_changed(document_id, since) -> bool:
    return db.session.scalar(select(exists().where(
        Attachment.document_id == document_id,
        or_(Attachment.created_at > since, Attachment.removed_at > since),
    )))


def attachment_count(document_id) -> int:
    return db.session.scalar(select(func.count()).select_from(
        _attachments(document_id).options().order_by(None).subquery()
    ))
