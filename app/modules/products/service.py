from app.common.errors import Conflict, NotFound, ValidationError
from app.common.records import assign, check_version, paginate
from app.core import audit_engine
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.product import Product, ProductCategory, Unit
from app.modules.products import repository

DETAILS = ("name", "category_id", "unit_id", "description", "specifications", "hsn_code",
           "gst_rate")


def list_products(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant.company.id, query), query)


def get_product(tenant: Tenant, product_id) -> Product:
    product = repository.by_id(tenant.company.id, product_id)
    if product is None:
        raise NotFound
    return product


def require_active(company_id, product_id, field: str = "product_id") -> Product:
    """For documents: a product that can still be requested or ordered."""
    product = repository.by_id(company_id, product_id)
    if product is None or not product.is_active:
        raise ValidationError(fields={field: ["Not an active product."]})
    return product


def require_unit(company_id, unit_id, field: str = "unit_id") -> Unit:
    unit = repository.list_item(Unit, company_id, unit_id)
    if unit is None or not unit.is_active:
        raise ValidationError(fields={field: ["Not an active unit."]})
    return unit


def create_product(tenant: Tenant, data: dict) -> Product:
    if repository.by_code(Product, tenant.company.id, data["code"]):
        raise Conflict("This product code is already used.", code="CODE_IN_USE")
    product = Product(company_id=tenant.company.id, code=data["code"])
    _fill(tenant, product, data)
    db.session.add(product)
    db.session.flush()
    _audit("product.created", product, after=("code", *DETAILS))
    db.session.commit()
    return product


def update_product(tenant: Tenant, product_id, data: dict) -> Product:
    """The code cannot change. Existing documents keep their own copy of the rest."""
    product = get_product(tenant, product_id)
    check_version(product, data["row_version"])
    before = audit_engine.snapshot(product, DETAILS)
    _fill(tenant, product, data)
    _audit("product.updated", product, before, DETAILS)
    db.session.commit()
    return product


def set_active(tenant: Tenant, product_id, active: bool) -> Product:
    product = get_product(tenant, product_id)
    if product.is_active != active:
        product.is_active = active
        _audit("product.activated" if active else "product.deactivated", product)
        db.session.commit()
    return product


# ---- categories and units

def list_items(tenant: Tenant, model, query: dict) -> dict:
    return paginate(repository.search_list(model, tenant.company.id, query), query)


def create_category(tenant: Tenant, data: dict) -> ProductCategory:
    _check_category_name(tenant, data["name"])
    return _add_item(ProductCategory(company_id=tenant.company.id, **data))


def create_unit(tenant: Tenant, data: dict) -> Unit:
    if repository.by_code(Unit, tenant.company.id, data["code"]):
        raise Conflict("This unit code is already used.", code="CODE_IN_USE")
    return _add_item(Unit(company_id=tenant.company.id, **data))


def update_category(tenant: Tenant, category_id, data: dict) -> ProductCategory:
    _check_category_name(tenant, data["name"], category_id)
    return _update_item(tenant, ProductCategory, category_id, data)


def update_unit(tenant: Tenant, unit_id, data: dict) -> Unit:
    return _update_item(tenant, Unit, unit_id, data)


def _check_category_name(tenant: Tenant, name: str, own_id=None) -> None:
    same_name = repository.category_by_name(tenant.company.id, name)
    if same_name and same_name.id != own_id:
        raise Conflict("This category name is already used.", code="NAME_IN_USE")


def _add_item(item):
    db.session.add(item)
    db.session.flush()
    _audit(f"{_kind(item)}.created", item, after=("name",))
    db.session.commit()
    return item


def _update_item(tenant: Tenant, model, item_id, data: dict):
    """Products keep a category or unit that was deactivated, but no new one can use it."""
    item = repository.list_item(model, tenant.company.id, item_id)
    if item is None:
        raise NotFound
    check_version(item, data["row_version"])
    names = ("name", "is_active")
    before = audit_engine.snapshot(item, names)
    assign(item, data, names)
    _audit(f"{_kind(item)}.updated", item, before, names)
    db.session.commit()
    return item


# ---- internal

def _fill(tenant: Tenant, product: Product, data: dict) -> None:
    for name, model in (("category_id", ProductCategory), ("unit_id", Unit)):
        if data[name] != getattr(product, name):
            item = repository.list_item(model, tenant.company.id, data[name])
            if item is None or not item.is_active:
                raise ValidationError(fields={name: ["Not found, or no longer in use."]})
    assign(product, data, DETAILS)


def _kind(row) -> str:
    return {ProductCategory: "product_category", Unit: "unit", Product: "product"}[type(row)]


def _audit(action, row, before=None, after=()) -> None:
    audit_engine.record(action, _kind(row), row.id, company_id=row.company_id, before=before,
                        after=audit_engine.snapshot(row, after) if after else None)
