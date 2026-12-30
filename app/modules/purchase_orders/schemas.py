from marshmallow import Schema, fields, validate

from app.common.fields import Text, gst_state, money, percent, quantity
from app.common.schemas import PageQuery
from app.core.document_engine.schemas import DocumentDetail, DocumentOutput
from app.modules.requisitions.schemas import CancelInput, LineProduct, SubmitInput

__all__ = ["CancelInput", "SubmitInput"]


class OrderItemInput(Schema):
    """Product and unit come from the approved requisition line."""

    requisition_item_id = fields.UUID(required=True)
    description = Text(max_length=500)
    specification = Text(max_length=4000)
    quantity = quantity(least=0, required=True, metadata={
        "description": "0 is only for taking a line out of an order that was already issued"})
    unit_price = money(required=True)
    discount = money(load_default=0, metadata={"description": "Amount for the whole line"})
    gst_rate = percent(load_default=None, allow_none=True, metadata={
        "description": "Default: the rate on the requisition"})


class OrderFields(Schema):
    supplier_id = fields.UUID(required=True)
    place_of_supply = gst_state(metadata={
        "description": "GST state code. Default: the company's own state"})
    payment_terms = Text(max_length=500)
    delivery_terms = Text(max_length=500)
    delivery_address = Text(max_length=500)
    expected_delivery = fields.Date(load_default=None, allow_none=True)
    remarks = Text(max_length=2000)
    items = fields.List(fields.Nested(OrderItemInput), required=True,
                        validate=validate.Length(1, 200))


class OrderCreate(OrderFields):
    pass


class OrderUpdate(OrderFields):
    row_version = fields.Integer(required=True, metadata={
        "description": "The row_version of the document"})


class ReviseInput(CancelInput):
    pass


class OrderQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)

    status = Text(max_length=30)
    project_id = fields.UUID(load_default=None)
    supplier_id = fields.UUID(load_default=None)
    requisition_id = fields.UUID(load_default=None)
    mine = fields.Boolean(load_default=False)


class SupplierQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)


class SupplierRef(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    gstin = fields.String()


class SupplierChoice(SupplierRef):
    state_code = fields.String()
    payment_terms = fields.String()


class OrderOutput(Schema):
    document = fields.Nested(DocumentOutput)
    supplier = fields.Nested(SupplierRef)
    order_date = fields.Date()
    expected_delivery = fields.Date()
    issued_revision_no = fields.Integer(metadata={
        "description": "The revision the supplier has. See /api/documents/{id}/revisions/{no}"})
    issued_at = fields.AwareDateTime()


class OrderItemOutput(LineProduct):
    requisition_item_id = fields.UUID()
    requisition_id = fields.UUID()
    requisition_number = fields.String()
    issued_quantity = fields.Decimal(as_string=True)
    available_quantity = fields.Decimal(as_string=True, metadata={
        "description": "The most this line can be: approved, less what other orders hold"})
    unit_price = fields.Decimal(as_string=True)
    discount = fields.Decimal(as_string=True)
    gst_rate = fields.Decimal(as_string=True)
    taxable = fields.Decimal(as_string=True)
    cgst = fields.Decimal(as_string=True)
    sgst = fields.Decimal(as_string=True)
    igst = fields.Decimal(as_string=True)
    total = fields.Decimal(as_string=True)


class OrderDetail(OrderOutput):
    document = fields.Nested(DocumentDetail)
    supplier_state = fields.String()
    place_of_supply = fields.String()
    payment_terms = fields.String()
    delivery_terms = fields.String()
    delivery_address = fields.String()
    remarks = fields.String()
    taxable = fields.Decimal(as_string=True)
    cgst = fields.Decimal(as_string=True)
    sgst = fields.Decimal(as_string=True)
    igst = fields.Decimal(as_string=True)
    total = fields.Decimal(as_string=True)
    items = fields.List(fields.Nested(OrderItemOutput))
