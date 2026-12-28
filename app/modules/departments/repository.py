from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.department import Department
from app.models.membership import CompanyMembership


def search(company_id, query: dict):
    statement = select(Department).where(Department.company_id == company_id).options(
        joinedload(Department.head).joinedload(CompanyMembership.user)
    ).order_by(Department.name, Department.id)
    if query["q"]:
        statement = statement.where(Department.name.icontains(query["q"], autoescape=True))
    if query["is_active"] is not None:
        statement = statement.where(Department.is_active == query["is_active"])
    return statement


def by_id(company_id, department_id) -> Department | None:
    return db.session.scalar(select(Department).where(
        Department.company_id == company_id, Department.id == department_id
    ))


def by_name(company_id, name: str) -> Department | None:
    return db.session.scalar(select(Department).where(
        Department.company_id == company_id, func.lower(Department.name) == name.lower()
    ))
