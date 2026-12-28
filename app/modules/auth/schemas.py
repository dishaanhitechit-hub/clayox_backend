from marshmallow import Schema, fields, validate

from app.common.fields import Email

password_input = {"required": True, "load_only": True, "validate": validate.Length(1, 128)}


class LoginInput(Schema):
    email = Email(required=True)
    password = fields.String(**password_input)
    client = fields.String(load_default="web", validate=validate.OneOf(["web", "mobile"]))


class RefreshInput(Schema):
    refresh_token = fields.String(load_default=None, allow_none=True, metadata={
        "description": "Mobile only. The web app sends its cookie instead."
    })


class ForgotPasswordInput(Schema):
    email = Email(required=True)


class ResetPasswordInput(Schema):
    token = fields.String(required=True, validate=validate.Length(1, 200))
    password = fields.String(**password_input)


class ChangePasswordInput(Schema):
    current_password = fields.String(**password_input)
    new_password = fields.String(**password_input)


class TokensOutput(Schema):
    access_token = fields.String()
    expires_in = fields.Integer(metadata={"description": "Seconds"})
    refresh_token = fields.String(metadata={"description": "Mobile only"})


class SessionOutput(Schema):
    id = fields.UUID()
    client = fields.String()
    ip_address = fields.String()
    user_agent = fields.String()
    created_at = fields.AwareDateTime()
    refreshed_at = fields.AwareDateTime()
    is_current = fields.Boolean()


class MyProject(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()


class MyCompany(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    is_company_admin = fields.Boolean()
    projects = fields.List(fields.Nested(MyProject))


class MeOutput(Schema):
    id = fields.UUID()
    email = fields.String()
    full_name = fields.String()
    phone = fields.String()
    is_super_admin = fields.Boolean()
    companies = fields.List(fields.Nested(MyCompany))
