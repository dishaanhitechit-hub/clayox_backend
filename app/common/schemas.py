"""Response format shared by every module: {"data": ...} or {"error": ...}."""
from functools import cache

from marshmallow import Schema, fields, validate

from app.common.fields import Text


class ErrorBody(Schema):
    code = fields.String(required=True)
    message = fields.String(required=True)
    fields_ = fields.Dict(data_key="fields", attribute="fields", allow_none=True)
    correlation_id = fields.String(required=True)


class ErrorResponse(Schema):
    error = fields.Nested(ErrorBody, required=True)


@cache  # one schema per type keeps OpenAPI names unique
def data_of(schema: type[Schema], *, many: bool = False) -> type[Schema]:
    """Schema for {"data": <schema>}. The view returns {"data": value}."""
    name = schema.__name__ + ("List" if many else "") + "Response"
    return type(name, (Schema,), {
        "data": fields.Nested(schema, many=many, required=True)
    })


class PageQuery(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(1, 100_000))
    page_size = fields.Integer(load_default=25, validate=validate.Range(1, 100))
    q = Text(max_length=100)
    is_active = fields.Boolean(load_default=None)


class PageMeta(Schema):
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


@cache
def page_of(schema: type[Schema]) -> type[Schema]:
    """Schema for {"data": [...], "meta": {...}}."""
    return type(schema.__name__ + "PageResponse", (Schema,), {
        "data": fields.Nested(schema, many=True, required=True),
        "meta": fields.Nested(PageMeta, required=True),
    })


class Done(Schema):
    ok = fields.Boolean()


DONE = {"data": {"ok": True}}
