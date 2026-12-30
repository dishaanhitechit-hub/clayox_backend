from sqlalchemy import exists, or_, select
from sqlalchemy.orm import contains_eager, joinedload

from app.core.tenant_management import scope
from app.extensions import db
from app.models.membership import CompanyMembership, ProjectMembership
from app.models.role import RoleAssignment
from app.models.user import User


def by_email(email: str) -> User | None:
    return db.session.scalar(select(User).where(User.email == email))


def members(company_id, query: dict):
    statement = (
        select(CompanyMembership).join(CompanyMembership.user)
        .options(contains_eager(CompanyMembership.user),
                 joinedload(CompanyMembership.department),
                 joinedload(CompanyMembership.reports_to).joinedload(CompanyMembership.user))
        .where(CompanyMembership.company_id == company_id)
        .order_by(User.full_name, CompanyMembership.id)
    )
    if query["q"]:
        statement = statement.where(or_(
            User.full_name.icontains(query["q"], autoescape=True),
            User.email.icontains(query["q"], autoescape=True),
        ))
    if query["is_active"] is not None:
        statement = statement.where(CompanyMembership.is_active == query["is_active"])
    if query["department_id"]:
        statement = statement.where(CompanyMembership.department_id == query["department_id"])
    if query["project_id"]:
        statement = statement.where(exists().where(
            ProjectMembership.membership_id == CompanyMembership.id,
            ProjectMembership.project_id == query["project_id"],
        ))
    if query["role_id"]:
        statement = statement.where(exists().where(
            RoleAssignment.membership_id == CompanyMembership.id,
            RoleAssignment.role_id == query["role_id"],
        ))
    return statement


def belongs_elsewhere(user_id, company_id) -> bool:
    with scope.everything():  # other companies are normally hidden
        return db.session.scalar(select(exists().where(
            CompanyMembership.user_id == user_id,
            CompanyMembership.company_id != company_id,
        )))
