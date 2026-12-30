from marshmallow import Schema, fields

from app.core.document_engine.schemas import DocumentProject


class DashboardQuery(Schema):
    project_id = fields.UUID(load_default=None)


class StatusTotal(Schema):
    status = fields.String()
    count = fields.Integer()
    amount = fields.Decimal(as_string=True)


class DashboardOutput(Schema):
    currency = fields.String()
    requisitions = fields.List(fields.Nested(StatusTotal))
    purchase_orders = fields.List(fields.Nested(StatusTotal))
    requisitions_to_order = fields.Integer()
    orders_to_issue = fields.Integer()


class TracedDocument(Schema):
    id = fields.UUID()
    doc_type = fields.String()
    doc_number = fields.String()
    status = fields.String()
    amount = fields.Decimal(as_string=True)
    currency = fields.String()
    project = fields.Nested(DocumentProject)


class TracedOrder(Schema):
    document = fields.Nested(TracedDocument, allow_none=True, metadata={
        "description": "Null when the user may not see this order"})
    held_quantity = fields.Decimal(as_string=True)
    order_quantity = fields.Decimal(as_string=True)
    released = fields.Boolean(metadata={"description": "The order was cancelled or rejected"})


class TracedItem(Schema):
    id = fields.UUID()
    product_code = fields.String(attribute="product.code")
    product_name = fields.String(attribute="product.name")
    unit_code = fields.String(attribute="unit.code")
    quantity = fields.Decimal(as_string=True)
    ordered_quantity = fields.Decimal(as_string=True)
    balance = fields.Decimal(as_string=True)
    orders = fields.List(fields.Nested(TracedOrder))


class TracedRequisition(Schema):
    document = fields.Nested(TracedDocument)
    items = fields.List(fields.Nested(TracedItem))
