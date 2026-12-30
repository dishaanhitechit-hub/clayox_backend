"""May this user do this, here? The only place that answers it.

A user's rights in a project are their company-wide roles plus their roles in
that project. Rights only add up; nothing is ever subtracted.
"""
from dataclasses import dataclass
from functools import wraps

from flask import g
from sqlalchemy import false, select

from app.common.errors import NotFound, PermissionDenied
from app.core.authorization import registry
from app.core.tenant_management.context import Tenant, select_tenant
from app.extensions import db
from app.models.permission import Permission
from app.models.project import Project
from app.models.role import RoleAssignment, role_permissions


@dataclass(frozen=True)
class Grants:
    company: frozenset[str]
    projects: dict  # project id -> frozenset of permission keys


def grants_of(membership) -> Grants:
    """Everything a member's roles allow. Roles in inactive projects do not count."""
    rows = db.session.execute(
        select(RoleAssignment.project_id, Permission.module, Permission.action)
        .join(role_permissions, role_permissions.c.role_id == RoleAssignment.role_id)
        .join(Permission, Permission.id == role_permissions.c.permission_id)
        .outerjoin(Project, Project.id == RoleAssignment.project_id)
        .where(RoleAssignment.membership_id == membership.id,
               RoleAssignment.project_id.is_(None) | Project.is_active)
    )
    found: dict = {}
    for project_id, module, action in rows:
        found.setdefault(project_id, set()).add(f"{module}.{action}")
    company = frozenset(found.pop(None, ()))
    return Grants(company, {key: frozenset(value) for key, value in found.items()})


def _grants(tenant: Tenant) -> Grants:
    if tenant.membership is None:
        return Grants(frozenset(), {})
    cache = g.setdefault("grants", {})
    if tenant.membership.id not in cache:
        cache[tenant.membership.id] = grants_of(tenant.membership)
    return cache[tenant.membership.id]


def allows_company_wide(tenant: Tenant, module: str, action: str) -> bool:
    if registry.get(module).administrative:
        if tenant.is_admin:
            return True
    elif tenant.user.is_super_admin and action == "view":
        return True
    return f"{module}.{action}" in _grants(tenant).company


def allows(tenant: Tenant, module: str, action: str, project_id) -> bool:
    return allows_company_wide(tenant, module, action) or (
        registry.get(module).by_project
        and f"{module}.{action}" in _grants(tenant).projects.get(project_id, ())
    )


def allowed_project_ids(tenant: Tenant, module: str, action: str) -> set:
    """Projects where a project role allows this."""
    key = f"{module}.{action}"
    return {project_id for project_id, keys in _grants(tenant).projects.items() if key in keys}


def allows_somewhere(tenant: Tenant, module: str, action: str) -> bool:
    """In the whole company, or in at least one project."""
    return allows_company_wide(tenant, module, action) or bool(
        allowed_project_ids(tenant, module, action))


def approves_something(tenant: Tenant) -> bool:
    grants = _grants(tenant)
    return any(key.endswith(".approve")
               for keys in (grants.company, *grants.projects.values()) for key in keys)


def check_project(tenant: Tenant, module: str, action: str, project_id) -> None:
    """For one record: the project must come from the stored record.

    Without the right to view, the record does not exist for this user.
    """
    g.project_checked = True
    if allows(tenant, module, action, project_id):
        return
    if allows(tenant, module, "view", project_id):
        raise PermissionDenied
    raise NotFound


def limit_to_projects(statement, project_column, tenant: Tenant, module: str,
                      action: str = "view"):
    """For lists: keep only rows of projects where the user may do this."""
    g.project_checked = True
    if allows_company_wide(tenant, module, action):
        return statement
    ids = allowed_project_ids(tenant, module, action)
    return statement.where(project_column.in_(ids) if ids else false())


def require_permission(module: str, action: str):
    """Guards a route and sets g.tenant.

    For modules with project roles this only proves the right exists in some
    project. The service must then call check_project() or limit_to_projects(),
    and the request fails if it does not.
    """
    key = f"{module}.{action}"

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            g.tenant = tenant = select_tenant()
            rules = registry.get(module)
            if action not in rules.actions:
                raise RuntimeError(f"{key} is not a registered permission")
            allowed = allows_company_wide(tenant, module, action) or (
                rules.by_project and allowed_project_ids(tenant, module, action)
            )
            if not allowed:
                raise PermissionDenied
            g.project_checked = False
            result = view(*args, **kwargs)
            if rules.by_project and not g.project_checked:
                raise RuntimeError(f"{view.__name__} did not check the project for {key}")
            return result
        return wrapper
    return decorator
