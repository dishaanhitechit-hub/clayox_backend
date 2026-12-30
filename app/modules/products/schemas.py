from marshmallow import Schema, fields, validate

from app.common.fields import Code, Text, percent
from app.common.schemas import PageQuery


class CategoryCreate(Schema):
    name = Text(max_length=100, required=True)


class CategoryUpdate(CategoryCreate):
    is_active = fields.Boolean(required=True)
    row_version = fields.Integer(required=True)


class CategoryOutput(Schema):
    id = fields.UUID()
    name = fields.String()
    is_active = fields.Boolean()
    row_version = fields.Integer()


class UnitCreate(Schema):
    code = Code(max_length=10, required=True, metadata={"example": "BAG"})
    name = Text(max_length=50, required=True)


class UnitUpdate(Schema):
    name = Text(max_length=50, required=True)
    is_active = fields.Boolean(required=True)
    row_version = fields.Integer(required=True)


class UnitOutput(CategoryOutput):
    code = fields.String()


class ProductFields(Schema):
    name = Text(max_length=200, required=True)
    category_id = fields.UUID(required=True)
    unit_id = fields.UUID(required=True)
    description = Text(max_length=2000)
    specifications = Text(max_length=4000)
    hsn_code = Text(max_length=8, validate=validate.Regexp(
        r"[0-9]{4}([0-9]{2}){0,2}\Z", error="An HSN or SAC code has 4, 6 or 8 digits."))
    # Any rate: the government changes them, so there is no fixed list here.
    gst_rate = percent(required=True, metadata={"example": "18.00"})


class ProductCreate(ProductFields):
    code = Code(max_length=30, required=True)


class ProductUpdate(ProductFields):
    row_version = fields.Integer(required=True)


class ProductQuery(PageQuery):
    category_id = fields.UUID(load_default=None)


class ProductOutput(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    category_id = fields.UUID()
    category_name = fields.String(attribute="category.name")
    unit_id = fields.UUID()
    unit_code = fields.String(attribute="unit.code")
    description = fields.String()
    specifications = fields.String()
    hsn_code = fields.String()
    gst_rate = fields.Decimal(as_string=True)
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()
