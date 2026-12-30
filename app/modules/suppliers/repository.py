from sqlalchemy import or_, select

from app.extensions import db
from app.models.supplier import Supplier


def search(company_id, query: dict):
    statement = select(Supplier).where(
        Supplier.company_id == company_id).order_by(Supplier.name, Supplier.id)
    if query["q"]:
        statement = statement.where(or_(*(
            column.icontains(query["q"], autoescape=True)
            for column in (Supplier.code, Supplier.name, Supplier.gstin))))
    if query["is_active"] is not None:
        statement = statement.where(Supplier.is_active == query["is_active"])
    return statement


def by_id(company_id, supplier_id) -> Supplier | None:
    return db.session.scalar(
        select(Supplier).where(Supplier.company_id == company_id, Supplier.id == supplier_id))


def by_value(company_id, name: str, value: str) -> Supplier | None:
    """name: a column that is unique in the company."""
    return db.session.scalar(select(Supplier).where(
        Supplier.company_id == company_id, getattr(Supplier, name) == value))
