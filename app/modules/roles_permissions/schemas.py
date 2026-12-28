from marshmallow import Schema, fields, validate

from app.common.fields import Text


class PermissionAction(Schema):
    key = fields.String(metadata={"example": "projects.edit"})
    description = fields.String()


class PermissionModule(Schema):
    module = fields.String()
    label = fields.String()
    by_project = fields.Boolean(metadata={
        "description": "False: only counts when the role is given for the whole company"
    })
    permissions = fields.List(fields.Nested(PermissionAction))


class ProjectPermissions(Schema):
    project_id = fields.UUID()
    permissions = fields.List(fields.String())


class MyPermissions(Schema):
    is_super_admin = fields.Boolean()
    is_company_admin = fields.Boolean()
    company = fields.List(fields.String())
    projects = fields.List(fields.Nested(ProjectPermissions))


class RoleCreate(Schema):
    name = Text(max_length=100, required=True)
    description = Text(max_length=500)
    permissions = fields.List(fields.String(), load_default=list,
                              validate=validate.Length(max=500))


class RoleUpdate(Schema):
    name = Text(max_length=100, required=True)
    description = Text(max_length=500)
    row_version = fields.Integer(required=True)


class RolePermissionsInput(Schema):
    permissions = fields.List(fields.String(), required=True, validate=validate.Length(max=500))
    row_version = fields.Integer(required=True)


class RoleOutput(Schema):
    id = fields.UUID()
    name = fields.String()
    description = fields.String()
    permissions = fields.Function(
        lambda role: [permission.key for permission in role.permissions],
        metadata={"type": "array", "items": {"type": "string"}},
    )
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()


class AssignmentInput(Schema):
    role_id = fields.UUID(required=True)
    project_id = fields.UUID(load_default=None, allow_none=True, metadata={
        "description": "Null gives the role in the whole company"
    })


class AssignmentsInput(Schema):
    assignments = fields.List(fields.Nested(AssignmentInput), required=True,
                              validate=validate.Length(max=500))
    row_version = fields.Integer(required=True)


class AssignmentOutput(AssignmentInput):
    role_name = fields.String(attribute="role.name")


class AssignmentsOutput(Schema):
    assignments = fields.List(fields.Nested(AssignmentOutput))
    row_version = fields.Integer()
