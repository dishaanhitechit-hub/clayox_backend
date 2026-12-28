from marshmallow import Schema, fields

from app.common.fields import Text


class DepartmentCreate(Schema):
    name = Text(max_length=150, required=True)
    head_user_id = fields.UUID(load_default=None, allow_none=True)


class DepartmentUpdate(DepartmentCreate):
    is_active = fields.Boolean(required=True)
    row_version = fields.Integer(required=True)


class DepartmentOutput(Schema):
    id = fields.UUID()
    name = fields.String()
    head_user_id = fields.UUID(attribute="head.user_id", dump_default=None)
    head_name = fields.String(attribute="head.user.full_name", dump_default=None)
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()
