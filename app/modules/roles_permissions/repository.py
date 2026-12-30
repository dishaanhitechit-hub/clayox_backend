from sqlalchemy import exists, func, select, tuple_
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models.approval_workflow import ApprovalLevelAssignee
from app.models.membership import ProjectMembership
from app.models.permission import Permission
from app.models.role import Role, RoleAssignment


def search(company_id, query: dict):
    statement = (select(Role).where(Role.company_id == company_id)
                 .options(selectinload(Role.permissions)).order_by(Role.name, Role.id))
    if query["q"]:
        statement = statement.where(Role.name.icontains(query["q"], autoescape=True))
    return statement


def by_id(company_id, role_id) -> Role | None:
    return db.session.scalar(
        select(Role).where(Role.company_id == company_id, Role.id == role_id)
    )


def by_name(company_id, name: str) -> Role | None:
    return db.session.scalar(select(Role).where(
        Role.company_id == company_id, func.lower(Role.name) == name.lower()
    ))


def permissions(keys: set[tuple[str, str]]) -> list[Permission]:
    return db.session.scalars(
        select(Permission).where(tuple_(Permission.module, Permission.action).in_(keys))
    ).all() if keys else []


def is_assigned(role_id) -> bool:
    return db.session.scalar(select(exists().where(RoleAssignment.role_id == role_id)))


def is_in_a_workflow(role_id) -> bool:
    return db.session.scalar(select(exists().where(ApprovalLevelAssignee.role_id == role_id)))


def assignments(membership_id) -> list[RoleAssignment]:
    return db.session.scalars(
        select(RoleAssignment).options(joinedload(RoleAssignment.role))
        .where(RoleAssignment.membership_id == membership_id)
        .order_by(RoleAssignment.created_at, RoleAssignment.id)
    ).all()


def role_ids(company_id, ids: set) -> set:
    return set(db.session.scalars(
        select(Role.id).where(Role.company_id == company_id, Role.id.in_(ids))
    ))


def member_project_ids(membership_id) -> set:
    return set(db.session.scalars(
        select(ProjectMembership.project_id)
        .where(ProjectMembership.membership_id == membership_id)
    ))
