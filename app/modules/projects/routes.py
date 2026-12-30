from flask import g
from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, PageQuery, data_of, page_of
from app.core.authentication import require_super_admin
from app.core.authorization import require_permission
from app.core.tenant_management.context import require_company
from app.modules.projects import service
from app.modules.projects.schemas import (
    AvailableMemberQuery, MemberInput, ProjectCreate, ProjectOutput, ProjectUpdate,
)
from app.modules.users.schemas import ColleagueOutput, UserOutput

blp = Blueprint("projects", __name__, url_prefix="/api/projects",
                description="Projects of the selected company")


@blp.get("")
@require_company
@blp.arguments(PageQuery, location="query")
@blp.response(200, page_of(ProjectOutput))
def list_projects(query):
    """The projects this user belongs to, or all of them with company-wide rights."""
    return service.list_projects(g.tenant, query)


@blp.post("")
@require_super_admin
@require_company
@blp.arguments(ProjectCreate)
@blp.response(201, data_of(ProjectOutput))
def create_project(data):
    return {"data": service.create_project(g.tenant, data)}


@blp.get("/<uuid:project_id>")
@require_company
@blp.response(200, data_of(ProjectOutput))
def get_project(project_id):
    return {"data": service.get_project(g.tenant, project_id)}


@blp.put("/<uuid:project_id>")
@require_permission("projects", "edit")
@blp.arguments(ProjectUpdate)
@blp.response(200, data_of(ProjectOutput))
def update_project(data, project_id):
    return {"data": service.update_project(g.tenant, project_id, data)}


@blp.post("/<uuid:project_id>/activate")
@require_super_admin
@require_company
@blp.response(200, data_of(ProjectOutput))
def activate(project_id):
    return {"data": service.set_active(g.tenant, project_id, True)}


@blp.post("/<uuid:project_id>/deactivate")
@require_super_admin
@require_company
@blp.response(200, data_of(ProjectOutput))
def deactivate(project_id):
    return {"data": service.set_active(g.tenant, project_id, False)}


@blp.get("/<uuid:project_id>/members")
@require_permission("projects", "configure")
@blp.response(200, data_of(UserOutput, many=True))
def list_members(project_id):
    return {"data": service.list_members(g.tenant, project_id)}


@blp.get("/<uuid:project_id>/available-members")
@require_permission("projects", "configure")
@blp.arguments(AvailableMemberQuery, location="query")
@blp.response(200, page_of(ColleagueOutput))
def list_available_members(query, project_id):
    """People who can still be added. Does not need the right to see all users."""
    return service.list_available_members(g.tenant, project_id, query)


@blp.post("/<uuid:project_id>/members")
@require_permission("projects", "configure")
@blp.arguments(MemberInput)
@blp.response(201, data_of(UserOutput))
def add_member(data, project_id):
    return {"data": service.add_member(g.tenant, project_id, data["user_id"])}


@blp.delete("/<uuid:project_id>/members/<uuid:user_id>")
@require_permission("projects", "configure")
@blp.response(200, data_of(Done))
def remove_member(project_id, user_id):
    service.remove_member(g.tenant, project_id, user_id)
    return DONE
