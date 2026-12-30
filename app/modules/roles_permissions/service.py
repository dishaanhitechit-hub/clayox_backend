from datetime import UTC, datetime

from app.common.errors import Conflict, NotFound, ValidationError
from app.common.records import check_version, paginate
from app.core import audit_engine, authorization
from app.core.authorization import registry
from app.core.tenant_management.context import Tenant, find_member
from app.extensions import db
from app.models.role import Role, RoleAssignment
from app.modules.roles_permissions import repository


def catalogue() -> list[dict]:
    return [{
        "module": item.module, "label": item.label, "by_project": item.by_project,
        "permissions": [{"key": f"{item.module}.{action}", "description": text}
                        for action, text in item.actions.items()],
    } for item in registry.catalogue()]


def my_permissions(tenant: Tenant) -> dict:
    """What the signed-in user can do, so apps can hide what would be refused."""
    keys = [(item.module, action) for item in registry.catalogue() for action in item.actions]
    projects = (authorization.grants_of(tenant.membership).projects
                if tenant.membership else {})
    return {
        "is_super_admin": tenant.user.is_super_admin,
        "is_company_admin": bool(tenant.membership and tenant.membership.is_company_admin),
        "company": [f"{m}.{a}" for m, a in keys
                    if authorization.allows_company_wide(tenant, m, a)],
        "projects": [
            {"project_id": project_id, "permissions": [
                f"{m}.{a}" for m, a in keys if authorization.allows(tenant, m, a, project_id)
            ]} for project_id in projects
        ],
    }


# ---- roles

def list_roles(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant.company.id, query), query)


def get_role(tenant: Tenant, role_id) -> Role:
    role = repository.by_id(tenant.company.id, role_id)
    if role is None:
        raise NotFound
    return role


def create_role(tenant: Tenant, data: dict) -> Role:
    _check_name(tenant, data["name"])
    role = Role(company_id=tenant.company.id, name=data["name"],
                description=data["description"],
                permissions=_find_permissions(data["permissions"]))
    db.session.add(role)
    db.session.flush()
    _audit("role.created", role, after=_state(role))
    db.session.commit()
    return role


def update_role(tenant: Tenant, role_id, data: dict) -> Role:
    role = get_role(tenant, role_id)
    check_version(role, data["row_version"])
    _check_name(tenant, data["name"], role)
    before = _state(role)
    role.name, role.description = data["name"], data["description"]
    _audit("role.updated", role, before, _state(role))
    db.session.commit()
    return role


def set_permissions(tenant: Tenant, role_id, data: dict) -> Role:
    """Replaces the list. Everyone with the role is affected at once."""
    role = get_role(tenant, role_id)
    check_version(role, data["row_version"])
    before = _state(role)
    role.permissions = _find_permissions(data["permissions"])
    role.updated_at = datetime.now(UTC)  # a new version, though only links changed
    db.session.flush()
    _audit("role.permissions_changed", role, before, _state(role))
    db.session.commit()
    return role


def delete_role(tenant: Tenant, role_id) -> None:
    role = get_role(tenant, role_id)
    if repository.is_assigned(role.id):
        raise Conflict("People still have this role. Remove it from them first.",
                       code="ROLE_IN_USE")
    if repository.is_in_a_workflow(role.id):
        raise Conflict("This role is part of an approval workflow, so it is kept.",
                       code="ROLE_IN_USE")
    _audit("role.deleted", role, before=_state(role))
    db.session.delete(role)
    db.session.commit()


# ---- who has which role

def get_assignments(tenant: Tenant, user_id) -> dict:
    member = _member(tenant, user_id)
    return {"assignments": repository.assignments(member.id),
            "row_version": member.row_version}


def set_assignments(tenant: Tenant, user_id, data: dict) -> dict:
    """Replaces all of a person's roles in this company."""
    member = _member(tenant, user_id)
    check_version(member, data["row_version"])
    wanted = {(item["role_id"], item["project_id"]) for item in data["assignments"]}
    roles = {role_id for role_id, _ in wanted}
    if roles - repository.role_ids(tenant.company.id, roles):
        raise ValidationError(fields={"assignments": ["A role was not found."]})
    projects = {project_id for _, project_id in wanted if project_id}
    if projects - repository.member_project_ids(member.id):
        raise ValidationError(fields={
            "assignments": ["Add the person to the project before giving a role in it."]
        })

    current = repository.assignments(member.id)
    before = _describe(current)
    for row in current:
        if (row.role_id, row.project_id) not in wanted:
            db.session.delete(row)
    existing = {(row.role_id, row.project_id) for row in current}
    for role_id, project_id in wanted - existing:
        db.session.add(RoleAssignment(
            company_id=tenant.company.id, membership_id=member.id,
            role_id=role_id, project_id=project_id,
        ))
    member.updated_at = datetime.now(UTC)
    db.session.flush()
    audit_engine.record("user.roles_changed", "user", user_id, company_id=tenant.company.id,
                        before=before, after=_describe(repository.assignments(member.id)))
    db.session.commit()
    return get_assignments(tenant, user_id)


def _member(tenant: Tenant, user_id):
    member = find_member(tenant.company.id, user_id, active_only=False)
    if member is None:
        raise NotFound
    return member


def _check_name(tenant: Tenant, name: str, role: Role | None = None) -> None:
    same_name = repository.by_name(tenant.company.id, name)
    if same_name and same_name is not role:
        raise Conflict("This role name is already used.", code="NAME_IN_USE")


def _find_permissions(keys: list[str]) -> list:
    known = {f"{item.module}.{action}" for item in registry.catalogue()
             for action in item.actions}
    unknown = sorted(set(keys) - known)
    if unknown:
        raise ValidationError(fields={
            "permissions": [f"Unknown permission: {key[:80]}" for key in unknown[:10]]
        })
    return repository.permissions({tuple(key.split(".")) for key in keys})


def _state(role: Role) -> dict:
    return {"name": role.name, "description": role.description,
            "permissions": sorted(permission.key for permission in role.permissions)}


def _describe(rows) -> dict:
    return {"roles": [
        {"role": row.role.name, "role_id": str(row.role_id),
         "project_id": str(row.project_id) if row.project_id else None} for row in rows
    ]}


def _audit(action, role, before=None, after=None) -> None:
    audit_engine.record(action, "role", role.id, company_id=role.company_id,
                        before=before, after=after)
