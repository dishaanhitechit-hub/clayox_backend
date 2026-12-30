from flask import g
from flask_smorest import Blueprint

from app.common.schemas import PageQuery, data_of, page_of
from app.core.authorization import require_permission
from app.core.tenant_management.context import require_company
from app.models.product import ProductCategory, Unit
from app.modules.products import service
from app.modules.products.schemas import (
    CategoryCreate, CategoryOutput, CategoryUpdate, ProductCreate, ProductOutput, ProductQuery,
    ProductUpdate, UnitCreate, UnitOutput, UnitUpdate,
)

blp = Blueprint("products", __name__, url_prefix="/api/products",
                description="Products, their categories and units")


@blp.get("")
@require_company
@blp.arguments(ProductQuery, location="query")
@blp.response(200, page_of(ProductOutput))
def list_products(query):
    return service.list_products(g.tenant, query)


@blp.post("")
@require_permission("products", "create")
@blp.arguments(ProductCreate)
@blp.response(201, data_of(ProductOutput))
def create_product(data):
    return {"data": service.create_product(g.tenant, data)}


@blp.get("/<uuid:product_id>")
@require_company
@blp.response(200, data_of(ProductOutput))
def get_product(product_id):
    return {"data": service.get_product(g.tenant, product_id)}


@blp.put("/<uuid:product_id>")
@require_permission("products", "edit")
@blp.arguments(ProductUpdate)
@blp.response(200, data_of(ProductOutput))
def update_product(data, product_id):
    return {"data": service.update_product(g.tenant, product_id, data)}


@blp.post("/<uuid:product_id>/activate")
@require_permission("products", "edit")
@blp.response(200, data_of(ProductOutput))
def activate(product_id):
    return {"data": service.set_active(g.tenant, product_id, True)}


@blp.post("/<uuid:product_id>/deactivate")
@require_permission("products", "edit")
@blp.response(200, data_of(ProductOutput))
def deactivate(product_id):
    """It can no longer be chosen. Existing documents keep it."""
    return {"data": service.set_active(g.tenant, product_id, False)}


# ---- categories

@blp.get("/categories")
@require_company
@blp.arguments(PageQuery, location="query")
@blp.response(200, page_of(CategoryOutput))
def list_categories(query):
    return service.list_items(g.tenant, ProductCategory, query)


@blp.post("/categories")
@require_permission("products", "configure")
@blp.arguments(CategoryCreate)
@blp.response(201, data_of(CategoryOutput))
def create_category(data):
    return {"data": service.create_category(g.tenant, data)}


@blp.put("/categories/<uuid:category_id>")
@require_permission("products", "configure")
@blp.arguments(CategoryUpdate)
@blp.response(200, data_of(CategoryOutput))
def update_category(data, category_id):
    return {"data": service.update_category(g.tenant, category_id, data)}


# ---- units

@blp.get("/units")
@require_company
@blp.arguments(PageQuery, location="query")
@blp.response(200, page_of(UnitOutput))
def list_units(query):
    return service.list_items(g.tenant, Unit, query)


@blp.post("/units")
@require_permission("products", "configure")
@blp.arguments(UnitCreate)
@blp.response(201, data_of(UnitOutput))
def create_unit(data):
    return {"data": service.create_unit(g.tenant, data)}


@blp.put("/units/<uuid:unit_id>")
@require_permission("products", "configure")
@blp.arguments(UnitUpdate)
@blp.response(200, data_of(UnitOutput))
def update_unit(data, unit_id):
    return {"data": service.update_unit(g.tenant, unit_id, data)}
