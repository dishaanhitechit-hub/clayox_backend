from marshmallow import Schema, fields

from app.common.fields import Email, Text, phone
from app.common.schemas import PageQuery


class MemberFields(Schema):
    phone = phone()
    job_title = Text(max_length=100)
    department_id = fields.UUID(load_default=None, allow_none=True)
    reports_to_user_id = fields.UUID(load_default=None, allow_none=True)


class UserCreate(MemberFields):
    email = Email(required=True)
    full_name = Text(max_length=150, required=True)


class UserUpdate(MemberFields):
    full_name = Text(max_length=150, required=True)
    row_version = fields.Integer(required=True)


class UserQuery(PageQuery):
    department_id = fields.UUID(load_default=None)
    project_id = fields.UUID(load_default=None)
    role_id = fields.UUID(load_default=None)


class UserOutput(Schema):
    """A person as seen inside one company."""

    id = fields.UUID(attribute="user.id")
    email = fields.String(attribute="user.email")
    full_name = fields.String(attribute="user.full_name")
    phone = fields.String(attribute="user.phone")
    is_locked = fields.Function(
        lambda row: not row.user.is_active, metadata={"type": "boolean"}
    )
    job_title = fields.String()
    department_id = fields.UUID()
    department_name = fields.String(attribute="department.name", dump_default=None)
    reports_to_user_id = fields.UUID(attribute="reports_to.user_id", dump_default=None)
    reports_to_name = fields.String(attribute="reports_to.user.full_name", dump_default=None)
    is_company_admin = fields.Boolean()
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()


class ColleagueOutput(Schema):
    """Just enough to choose the right person."""

    id = fields.UUID(attribute="user.id")
    full_name = fields.String(attribute="user.full_name")
    email = fields.String(attribute="user.email")
    job_title = fields.String()
    department_name = fields.String(attribute="department.name", dump_default=None)


class PasswordLink(Schema):
    url = fields.String()
    expires_at = fields.AwareDateTime()


class UserCreated(Schema):
    user = fields.Nested(UserOutput)
    password_link = fields.Nested(PasswordLink, allow_none=True, metadata={
        "description": "Shown once. Null when the account already has a password."
    })
