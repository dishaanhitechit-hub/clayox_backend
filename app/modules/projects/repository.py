from sqlalchemy import delete, or_, select
from sqlalchemy.orm import contains_eager, joinedload

from app.core.authorization import allows_company_wide
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.membership import CompanyMembership, ProjectMembership
from app.models.project import Project
from app.models.role import RoleAssignment
from app.models.user import User


def visible(tenant: Tenant):
    """Admins see every project. Others see active ones: their own, or all of
    them if a company-wide role lets them view projects."""
    statement = select(Project).where(Project.company_id == tenant.company.id)
    if tenant.is_admin:
        return statement
    statement = statement.where(Project.is_active)
    if not allows_company_wide(tenant, "projects", "view"):
        statement = statement.where(Project.id.in_(
            select(ProjectMembership.project_id).where(
                ProjectMembership.membership_id == tenant.membership.id
            )
        ))
    return statement


def search(tenant: Tenant, query: dict):
    statement = visible(tenant).order_by(Project.name, Project.id)
    if query["q"]:
        statement = statement.where(or_(
            Project.name.icontains(query["q"], autoescape=True),
            Project.code.icontains(query["q"], autoescape=True),
        ))
    if query["is_active"] is not None:
        statement = statement.where(Project.is_active == query["is_active"])
    return statement


def by_id(tenant: Tenant, project_id) -> Project | None:
    return db.session.scalar(visible(tenant).where(Project.id == project_id))


def by_code(company_id, code: str) -> Project | None:
    return db.session.scalar(
        select(Project).where(Project.company_id == company_id, Project.code == code)
    )


def members(project_id) -> list[CompanyMembership]:
    return db.session.scalars(
        select(CompanyMembership).join(CompanyMembership.user)
        .join(ProjectMembership, ProjectMembership.membership_id == CompanyMembership.id)
        .options(contains_eager(CompanyMembership.user),
                 joinedload(CompanyMembership.reports_to))
        .where(ProjectMembership.project_id == project_id)
        .order_by(User.full_name, CompanyMembership.id)
    ).all()


def delete_roles(project_id, membership_id) -> None:
    db.session.execute(delete(RoleAssignment).where(
        RoleAssignment.project_id == project_id,
        RoleAssignment.membership_id == membership_id,
    ))


def link(project_id, membership_id) -> ProjectMembership | None:
    return db.session.scalar(select(ProjectMembership).where(
        ProjectMembership.project_id == project_id,
        ProjectMembership.membership_id == membership_id,
    ))
