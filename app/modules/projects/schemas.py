from marshmallow import Schema, ValidationError, fields, validates_schema

from app.common.fields import Code, Text
from app.common.schemas import PageQuery


class ProjectFields(Schema):
    name = Text(max_length=200, required=True)
    description = Text(max_length=2000)
    location = Text(max_length=300)
    start_date = fields.Date(load_default=None, allow_none=True)
    end_date = fields.Date(load_default=None, allow_none=True)

    @validates_schema
    def dates_in_order(self, data, **kwargs):
        start, end = data.get("start_date"), data.get("end_date")
        if start and end and end < start:
            raise ValidationError("The end date is before the start date.", "end_date")


class ProjectCreate(ProjectFields):
    code = Code(max_length=20, required=True)


class ProjectUpdate(ProjectFields):
    row_version = fields.Integer(required=True)


class ProjectOutput(Schema):
    id = fields.UUID()
    company_id = fields.UUID()
    code = fields.String()
    name = fields.String()
    description = fields.String()
    location = fields.String()
    start_date = fields.Date()
    end_date = fields.Date()
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()


class AvailableMemberQuery(PageQuery):
    class Meta:
        exclude = ("is_active",)


class MemberInput(Schema):
    user_id = fields.UUID(required=True)
