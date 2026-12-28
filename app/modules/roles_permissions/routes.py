"""Only Company Admins manage roles. A role that could grant roles would let
people give themselves any right."""
from flask import g
from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, PageQuery, data_of, page_of
from app.core.tenant_management.context import require_company, require_company_admin
from app.modules.roles_permissions import service
from app.modules.roles_permissions.schemas import (
    MyPermissions, PermissionModule, RoleCreate, RoleOutput, RolePermissionsInput, RoleUpdate,
)

roles = Blueprint("roles", __name__, url_prefix="/api/roles",
                  description="Roles of the selected company")
permissions = Blueprint("permissions", __name__, url_prefix="/api/permissions",
                        description="What can be allowed, and what I may do")


@permissions.get("")
@require_company_admin
@permissions.response(200, data_of(PermissionModule, many=True))
def list_permissions():
    """Every permission a role can contain."""
    return {"data": service.catalogue()}


@permissions.get("/mine")
@require_company
@permissions.response(200, data_of(MyPermissions))
def my_permissions():
    """My rights in the selected company and in each project."""
    return {"data": service.my_permissions(g.tenant)}


@roles.get("")
@require_company_admin
@roles.arguments(PageQuery, location="query")
@roles.response(200, page_of(RoleOutput))
def list_roles(query):
    return service.list_roles(g.tenant, query)


@roles.post("")
@require_company_admin
@roles.arguments(RoleCreate)
@roles.response(201, data_of(RoleOutput))
def create_role(data):
    return {"data": service.create_role(g.tenant, data)}


@roles.get("/<uuid:role_id>")
@require_company_admin
@roles.response(200, data_of(RoleOutput))
def get_role(role_id):
    return {"data": service.get_role(g.tenant, role_id)}


@roles.put("/<uuid:role_id>")
@require_company_admin
@roles.arguments(RoleUpdate)
@roles.response(200, data_of(RoleOutput))
def update_role(data, role_id):
    return {"data": service.update_role(g.tenant, role_id, data)}


@roles.put("/<uuid:role_id>/permissions")
@require_company_admin
@roles.arguments(RolePermissionsInput)
@roles.response(200, data_of(RoleOutput))
def set_permissions(data, role_id):
    """Replaces the role's permissions."""
    return {"data": service.set_permissions(g.tenant, role_id, data)}


@roles.delete("/<uuid:role_id>")
@require_company_admin
@roles.response(200, data_of(Done))
def delete_role(role_id):
    service.delete_role(g.tenant, role_id)
    return DONE
