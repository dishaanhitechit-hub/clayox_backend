from flask import g

from app.common.errors import Conflict, NotFound, PermissionDenied, ValidationError
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.authorization import allows
from app.core.tenant_management.context import Tenant, find_member
from app.extensions import db
from app.models.membership import CompanyMembership, ProjectMembership
from app.models.project import Project
from app.modules.projects import repository

DETAILS = ("name", "description", "location", "start_date", "end_date")


def list_projects(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant, query), query)


def get_project(tenant: Tenant, project_id) -> Project:
    project = repository.by_id(tenant, project_id)
    if project is None:
        raise NotFound
    return project


def _permitted_project(tenant: Tenant, project_id, action: str) -> Project:
    project = get_project(tenant, project_id)
    # Members may always see their project, so the answer here is 403, not 404.
    if not allows(tenant, "projects", action, project.id):
        raise PermissionDenied
    g.project_checked = True
    return project


def create_project(tenant: Tenant, data: dict) -> Project:
    if repository.by_code(tenant.company.id, data["code"]):
        raise Conflict("This project code is already used.", code="CODE_IN_USE")
    project = Project(company_id=tenant.company.id, **data)
    db.session.add(project)
    db.session.flush()
    _audit("project.created", project, after=("code", *DETAILS))
    db.session.commit()
    return project


def update_project(tenant: Tenant, project_id, data: dict) -> Project:
    """The code cannot change, because document numbers contain it."""
    project = _permitted_project(tenant, project_id, "edit")
    check_version(project, data["row_version"])
    before = audit_engine.snapshot(project, DETAILS)
    assign(project, data, DETAILS)
    _audit("project.updated", project, before=before, after=DETAILS)
    db.session.commit()
    return project


def set_active(tenant: Tenant, project_id, active: bool) -> Project:
    project = get_project(tenant, project_id)
    if project.is_active != active:
        project.is_active = active
        _audit("project.activated" if active else "project.deactivated", project)
        db.session.commit()
    return project


def list_members(tenant: Tenant, project_id) -> list[CompanyMembership]:
    return repository.members(_permitted_project(tenant, project_id, "configure").id)


def list_available_members(tenant: Tenant, project_id, query: dict) -> dict:
    project = _permitted_project(tenant, project_id, "configure")
    return paginate(repository.available_members(project, query), query)


def add_member(tenant: Tenant, project_id, user_id) -> CompanyMembership:
    project = _permitted_project(tenant, project_id, "configure")
    member = find_member(tenant.company.id, user_id)
    if member is None:
        raise ValidationError(fields={"user_id": ["Not an active user of this company."]})
    if repository.link(project.id, member.id):
        raise Conflict("This person is already in the project.", code="ALREADY_MEMBER")
    db.session.add(ProjectMembership(
        company_id=tenant.company.id, project_id=project.id, membership_id=member.id
    ))
    db.session.flush()
    audit_engine.record("project.member_added", "project", project.id,
                        company_id=project.company_id, after={"user_id": str(user_id)})
    db.session.commit()
    return member


def remove_member(tenant: Tenant, project_id, user_id) -> None:
    project = _permitted_project(tenant, project_id, "configure")
    member = find_member(tenant.company.id, user_id, active_only=False)
    link = member and repository.link(project.id, member.id)
    if not link:
        raise NotFound
    repository.delete_roles(project.id, member.id)  # project roles end with it
    db.session.delete(link)
    audit_engine.record("project.member_removed", "project", project.id,
                        company_id=project.company_id, before={"user_id": str(user_id)})
    db.session.commit()


def _audit(action, project, before=None, after=()) -> None:
    audit_engine.record(action, "project", project.id, company_id=project.company_id,
                        before=before,
                        after=audit_engine.snapshot(project, after) if after else None)
