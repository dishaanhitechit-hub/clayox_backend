from sqlalchemy import or_, select
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.company import Company
from app.models.membership import CompanyMembership


def companies(user, query: dict):
    statement = select(Company).order_by(Company.name, Company.id)
    if not user.is_super_admin:
        statement = statement.where(Company.is_active, Company.id.in_(
            select(CompanyMembership.company_id).where(
                CompanyMembership.user_id == user.id, CompanyMembership.is_active
            )
        ))
    if query["q"]:
        statement = statement.where(or_(
            Company.name.icontains(query["q"], autoescape=True),
            Company.code.icontains(query["q"], autoescape=True),
        ))
    if query["is_active"] is not None:
        statement = statement.where(Company.is_active == query["is_active"])
    return statement


def by_code(code: str) -> Company | None:
    return db.session.scalar(select(Company).where(Company.code == code))


def admins(company_id) -> list[CompanyMembership]:
    return db.session.scalars(
        select(CompanyMembership).options(joinedload(CompanyMembership.user)).where(
            CompanyMembership.company_id == company_id, CompanyMembership.is_company_admin
        ).order_by(CompanyMembership.created_at)
    ).all()
