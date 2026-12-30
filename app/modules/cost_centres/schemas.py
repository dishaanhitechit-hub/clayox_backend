from flask import g
from marshmallow import Schema, fields, post_dump

from app.common.fields import Code, Text, money
from app.common.schemas import PageQuery
from app.core.authorization import allows


class CostCentreFields(Schema):
    name = Text(max_length=200, required=True)
    description = Text(max_length=2000)
    budget = money(load_default=None, allow_none=True)


class CostCentreCreate(CostCentreFields):
    code = Code(max_length=30, required=True)
    project_id = fields.UUID(load_default=None, allow_none=True, metadata={
        "description": "Null: every project can use it"})


class CostCentreUpdate(CostCentreFields):
    row_version = fields.Integer(required=True)


class CostCentreQuery(PageQuery):
    project_id = fields.UUID(load_default=None)
    include_company_wide = fields.Boolean(load_default=False, metadata={
        "description": "With project_id: also those every project can use"})


class CostCentreOutput(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    description = fields.String()
    project_id = fields.UUID()
    project_code = fields.String(attribute="project.code", dump_default=None)
    budget = fields.Decimal(as_string=True, metadata={
        "description": "Null without the right to view budgets"})
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()

    @post_dump(pass_original=True)
    def hide_budget(self, data, original, **kwargs):
        if not allows(g.tenant, "cost_centres", "view", original.project_id):
            data["budget"] = None
        return data
