from marshmallow import Schema, fields, validate

from app.common.fields import Text, money, percent, quantity
from app.common.schemas import PageQuery
from app.core.document_engine.schemas import DocumentDetail, DocumentOutput
from app.modules.requisitions.constants import PRIORITIES


class RequisitionItemInput(Schema):
    id = fields.UUID(load_default=None, allow_none=True, metadata={
        "description": "Send it back for an existing line, so that changes are tracked"})
    product_id = fields.UUID(required=True)
    description = Text(max_length=500)
    specification = Text(max_length=4000)
    quantity = quantity(required=True)
    unit_id = fields.UUID(load_default=None, allow_none=True, metadata={
        "description": "Default: the product's unit"})
    est_unit_price = money(required=True)
    tax_rate = percent(load_default=None, allow_none=True, metadata={
        "description": "Default: the product's GST rate"})


class RequisitionFields(Schema):
    """A draft may be incomplete. Submitting needs items, a CC code and a date."""

    department_id = fields.UUID(load_default=None, allow_none=True)
    cost_centre_id = fields.UUID(load_default=None, allow_none=True)
    required_date = fields.Date(load_default=None, allow_none=True)
    priority = fields.String(load_default="NORMAL", validate=validate.OneOf(PRIORITIES))
    purpose = Text(max_length=500)
    remarks = Text(max_length=2000)
    items = fields.List(fields.Nested(RequisitionItemInput), load_default=list,
                        validate=validate.Length(max=200))


class RequisitionCreate(RequisitionFields):
    project_id = fields.UUID(required=True)


class RequisitionUpdate(RequisitionFields):
    row_version = fields.Integer(required=True, metadata={
        "description": "The row_version of the document"})


class SubmitInput(Schema):
    row_version = fields.Integer(required=True)


class CancelInput(SubmitInput):
    remarks = Text(max_length=2000, required=True)


class RequisitionQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)

    status = Text(max_length=30)
    project_id = fields.UUID(load_default=None)
    department_id = fields.UUID(load_default=None)
    cost_centre_id = fields.UUID(load_default=None)
    priority = fields.String(load_default=None, validate=validate.OneOf(PRIORITIES))
    mine = fields.Boolean(load_default=False)
    convertible = fields.Boolean(load_default=False, metadata={
        "description": "Only those with a quantity that can still be ordered"})


class CostCentreRef(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()


class RequisitionOutput(Schema):
    document = fields.Nested(DocumentOutput)
    requisition_date = fields.Date()
    required_date = fields.Date()
    priority = fields.String()
    purpose = fields.String()
    cost_centre = fields.Nested(CostCentreRef, allow_none=True)


class LineProduct(Schema):
    """Used by requisition and purchase order lines."""

    id = fields.UUID()
    line_no = fields.Integer()
    product_id = fields.UUID()
    product_code = fields.String(attribute="product.code")
    product_name = fields.String(attribute="product.name")
    description = fields.String()
    specification = fields.String()
    unit_id = fields.UUID()
    unit_code = fields.String(attribute="unit.code")
    quantity = fields.Decimal(as_string=True)


class ConvertibleItem(LineProduct):
    est_unit_price = fields.Decimal(as_string=True)
    tax_rate = fields.Decimal(as_string=True)
    ordered_quantity = fields.Decimal(as_string=True)
    balance = fields.Decimal(as_string=True, metadata={
        "description": "What can still be ordered"})


class RequisitionItemOutput(ConvertibleItem):
    subtotal = fields.Decimal(as_string=True)
    tax_amount = fields.Decimal(as_string=True)
    total = fields.Decimal(as_string=True)


class RequisitionDetail(RequisitionOutput):
    document = fields.Nested(DocumentDetail)
    remarks = fields.String()
    subtotal = fields.Decimal(as_string=True)
    tax_amount = fields.Decimal(as_string=True)
    total = fields.Decimal(as_string=True)
    items = fields.List(fields.Nested(RequisitionItemOutput))
