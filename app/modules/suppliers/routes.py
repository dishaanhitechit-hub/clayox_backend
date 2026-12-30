from flask import g
from flask_smorest import Blueprint

from app.common.schemas import data_of, page_of
from app.core.authorization import require_permission
from app.modules.suppliers import service
from app.modules.suppliers.schemas import (
    BankDetailsInput, BankDetailsOutput, SupplierCreate, SupplierOutput, SupplierQuery,
    SupplierUpdate,
)

blp = Blueprint("suppliers", __name__, url_prefix="/api/suppliers",
                description="Suppliers of the selected company")


@blp.get("")
@require_permission("suppliers", "view")
@blp.arguments(SupplierQuery, location="query")
@blp.response(200, page_of(SupplierOutput))
def list_suppliers(query):
    return service.list_suppliers(g.tenant, query)


@blp.post("")
@require_permission("suppliers", "create")
@blp.arguments(SupplierCreate)
@blp.response(201, data_of(SupplierOutput))
def create_supplier(data):
    return {"data": service.create_supplier(g.tenant, data)}


@blp.get("/<uuid:supplier_id>")
@require_permission("suppliers", "view")
@blp.response(200, data_of(SupplierOutput))
def get_supplier(supplier_id):
    return {"data": service.get_supplier(g.tenant, supplier_id)}


@blp.put("/<uuid:supplier_id>")
@require_permission("suppliers", "edit")
@blp.arguments(SupplierUpdate)
@blp.response(200, data_of(SupplierOutput))
def update_supplier(data, supplier_id):
    return {"data": service.update_supplier(g.tenant, supplier_id, data)}


@blp.post("/<uuid:supplier_id>/activate")
@require_permission("suppliers", "edit")
@blp.response(200, data_of(SupplierOutput))
def activate(supplier_id):
    return {"data": service.set_active(g.tenant, supplier_id, True)}


@blp.post("/<uuid:supplier_id>/deactivate")
@require_permission("suppliers", "edit")
@blp.response(200, data_of(SupplierOutput))
def deactivate(supplier_id):
    """It can no longer be chosen. Existing orders keep it."""
    return {"data": service.set_active(g.tenant, supplier_id, False)}


@blp.get("/<uuid:supplier_id>/bank-details")
@require_permission("suppliers", "configure")
@blp.response(200, data_of(BankDetailsOutput))
def get_bank_details(supplier_id):
    """The full account number. Each look is written to the audit log."""
    return {"data": service.get_bank_details(g.tenant, supplier_id)}


@blp.put("/<uuid:supplier_id>/bank-details")
@require_permission("suppliers", "configure")
@blp.arguments(BankDetailsInput)
@blp.response(200, data_of(BankDetailsOutput))
def set_bank_details(data, supplier_id):
    return {"data": service.set_bank_details(g.tenant, supplier_id, data)}
