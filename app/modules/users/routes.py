from flask import g
from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, data_of, page_of
from app.core.authentication import require_super_admin
from app.core.authorization import require_permission
from app.core.tenant_management.context import require_company_admin
from app.modules.roles_permissions import service as roles
from app.modules.roles_permissions.schemas import AssignmentsInput, AssignmentsOutput
from app.modules.users import service
from app.modules.users.schemas import (
    PasswordLink, UserCreate, UserCreated, UserOutput, UserQuery, UserUpdate,
)

blp = Blueprint("users", __name__, url_prefix="/api/users",
                description="People in the selected company")


@blp.get("")
@require_permission("users", "view")
@blp.arguments(UserQuery, location="query")
@blp.response(200, page_of(UserOutput))
def list_users(query):
    return service.list_users(g.tenant, query)


@blp.post("")
@require_permission("users", "create")
@blp.arguments(UserCreate)
@blp.response(201, data_of(UserCreated))
def create_user(data):
    """Returns a one-time link with which the person chooses their password."""
    return {"data": service.create_user(g.tenant, data)}


@blp.get("/<uuid:user_id>")
@require_permission("users", "view")
@blp.response(200, data_of(UserOutput))
def get_user(user_id):
    return {"data": service.get_user(g.tenant, user_id)}


@blp.put("/<uuid:user_id>")
@require_permission("users", "edit")
@blp.arguments(UserUpdate)
@blp.response(200, data_of(UserOutput))
def update_user(data, user_id):
    return {"data": service.update_user(g.tenant, user_id, data)}


@blp.post("/<uuid:user_id>/activate")
@require_permission("users", "edit")
@blp.response(200, data_of(UserOutput))
def activate(user_id):
    return {"data": service.set_active(g.tenant, user_id, True)}


@blp.post("/<uuid:user_id>/deactivate")
@require_permission("users", "edit")
@blp.response(200, data_of(UserOutput))
def deactivate(user_id):
    """Ends access to this company only."""
    return {"data": service.set_active(g.tenant, user_id, False)}


@blp.post("/<uuid:user_id>/password-link")
@require_company_admin
@blp.response(201, data_of(PasswordLink))
def password_link(user_id):
    return {"data": service.new_password_link(g.tenant, user_id)}


@blp.get("/<uuid:user_id>/assignments")
@require_company_admin
@blp.response(200, data_of(AssignmentsOutput))
def get_assignments(user_id):
    """The person's roles, for the whole company and per project."""
    return {"data": roles.get_assignments(g.tenant, user_id)}


@blp.put("/<uuid:user_id>/assignments")
@require_company_admin
@blp.arguments(AssignmentsInput)
@blp.response(200, data_of(AssignmentsOutput))
def set_assignments(data, user_id):
    """Replaces the person's roles in this company."""
    return {"data": roles.set_assignments(g.tenant, user_id, data)}


@blp.post("/<uuid:user_id>/lock")
@require_super_admin
@blp.response(200, data_of(Done))
def lock(user_id):
    """Super Admin: block the account everywhere and sign it out."""
    service.set_locked(user_id, True)
    return DONE


@blp.post("/<uuid:user_id>/unlock")
@require_super_admin
@blp.response(200, data_of(Done))
def unlock(user_id):
    service.set_locked(user_id, False)
    return DONE
