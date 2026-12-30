from flask import g
from flask_smorest.fields import Upload
from marshmallow import Schema, fields

from app.common.fields import Text
from app.common.schemas import PageQuery
from app.core.document_engine import registry
from app.core.document_engine.statuses import EVENT_LABELS


class Person(Schema):
    id = fields.UUID()
    full_name = fields.String()


class DocumentProject(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()


class DocumentTypeOutput(Schema):
    code = fields.String()
    label = fields.String()
    module = fields.String()


class DocumentQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)

    doc_type = Text(max_length=40)
    status = Text(max_length=30)
    project_id = fields.UUID(load_default=None)
    mine = fields.Boolean(load_default=False)


class EventQuery(PageQuery):
    class Meta:
        exclude = ("is_active", "q")

    event_type = Text(max_length=50)
    user_id = fields.UUID(load_default=None)


class RevisionQuery(PageQuery):
    class Meta:
        exclude = ("is_active", "q")


class DocumentOutput(Schema):
    id = fields.UUID()
    doc_type = fields.String()
    doc_type_label = fields.Function(
        lambda row: registry.get(row.doc_type).label, metadata={"type": "string"}
    )
    doc_number = fields.String()
    title = fields.String()
    module = fields.String()
    project = fields.Nested(DocumentProject)
    department_id = fields.UUID()
    status = fields.String()
    current_revision = fields.Integer()
    amount = fields.Decimal(as_string=True)
    currency = fields.String()
    created_by = fields.Nested(Person)
    created_at = fields.AwareDateTime()
    updated_at = fields.AwareDateTime()
    row_version = fields.Integer()


class DocumentDetail(DocumentOutput):
    available_actions = fields.Method("get_actions", metadata={
        "type": "array", "items": {"type": "string"},
        "description": "Show exactly these buttons",
    })

    def get_actions(self, document):
        # Imported here because service.py is the layer above this one.
        from app.core.document_engine.service import available_actions
        return available_actions(g.tenant, document)


class TimelineEntry(Schema):
    id = fields.Integer()
    occurred_at = fields.AwareDateTime()
    event_type = fields.String()
    label = fields.Function(
        lambda row: EVENT_LABELS.get(row.event_type, row.event_type.replace("_", " ").title()),
        metadata={"type": "string"},
    )
    actor = fields.Nested(Person, allow_none=True)
    revision_no = fields.Integer()
    remarks = fields.String()
    details = fields.Dict()


class EventOutput(TimelineEntry):
    document_id = fields.UUID()
    doc_type = fields.String()
    company_id = fields.UUID()
    project_id = fields.UUID()
    previous_status = fields.String()
    new_status = fields.String()
    correlation_id = fields.UUID()


class RevisionOutput(Schema):
    revision_no = fields.Integer()
    created_at = fields.AwareDateTime()
    created_by = fields.Nested(Person)
    change_count = fields.Function(lambda row: len(row.changes), metadata={"type": "integer"})


class ChangeOutput(Schema):
    path = fields.String()
    before = fields.Raw()
    after = fields.Raw()


class RevisionDetail(RevisionOutput):
    snapshot = fields.Dict()
    changes = fields.List(fields.Nested(ChangeOutput))


class AttachmentInput(Schema):
    file = Upload(required=True)


class AttachmentOutput(Schema):
    id = fields.UUID()
    file_name = fields.String()
    content_type = fields.String()
    size = fields.Integer()
    revision_no = fields.Integer()
    uploaded_by = fields.Nested(Person)
    created_at = fields.AwareDateTime()
