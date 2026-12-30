from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.product import Product, ProductCategory, Unit


def search(company_id, query: dict):
    statement = select(Product).where(Product.company_id == company_id).options(
        joinedload(Product.category), joinedload(Product.unit)
    ).order_by(Product.name, Product.id)
    if query["q"]:
        statement = statement.where(or_(
            Product.code.icontains(query["q"], autoescape=True),
            Product.name.icontains(query["q"], autoescape=True),
        ))
    if query["is_active"] is not None:
        statement = statement.where(Product.is_active == query["is_active"])
    if query["category_id"]:
        statement = statement.where(Product.category_id == query["category_id"])
    return statement


def by_id(company_id, product_id) -> Product | None:
    return db.session.scalar(select(Product).options(
        joinedload(Product.category), joinedload(Product.unit)
    ).where(Product.company_id == company_id, Product.id == product_id))


def by_code(model, company_id, code: str):
    return db.session.scalar(
        select(model).where(model.company_id == company_id, model.code == code))


# ---- categories and units: two short lists that work the same way

def search_list(model, company_id, query: dict):
    statement = select(model).where(model.company_id == company_id).order_by(model.name, model.id)
    if query["q"]:
        wanted = model.name.icontains(query["q"], autoescape=True)
        if model is Unit:
            wanted = or_(wanted, Unit.code.icontains(query["q"], autoescape=True))
        statement = statement.where(wanted)
    if query["is_active"] is not None:
        statement = statement.where(model.is_active == query["is_active"])
    return statement


def list_item(model, company_id, item_id):
    return db.session.scalar(
        select(model).where(model.company_id == company_id, model.id == item_id))


def category_by_name(company_id, name: str) -> ProductCategory | None:
    return db.session.scalar(select(ProductCategory).where(
        ProductCategory.company_id == company_id,
        func.lower(ProductCategory.name) == name.lower()))
