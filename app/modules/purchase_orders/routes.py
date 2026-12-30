from flask import g
from flask_smorest import Blueprint

from app.common.schemas import data_of, page_of
from app.core.authorization import require_permission
from app.modules.purchase_orders import service
from app.modules.purchase_orders.schemas import (
    CancelInput, OrderCreate, OrderDetail, OrderOutput, OrderQuery, OrderUpdate, ReviseInput,
    SubmitInput, SupplierChoice, SupplierQuery,
)

blp = Blueprint("purchase_orders", __name__, url_prefix="/api/purchase-orders",
                description="Purchase orders, made from approved requisitions")


@blp.get("")
@require_permission("purchase_orders", "view")
@blp.arguments(OrderQuery, location="query")
@blp.response(200, page_of(OrderOutput))
def list_orders(query):
    return service.list_orders(g.tenant, query)


@blp.post("/from-requisition")
@require_permission("purchase_orders", "create")
@blp.arguments(OrderCreate)
@blp.response(201, data_of(OrderDetail))
def create_order(data):
    """Saves a draft from one or more requisitions of the same project. Send an
    Idempotency-Key header, so that a retry creates nothing new."""
    return {"data": service.create_order(g.tenant, data)}


@blp.get("/suppliers")
@require_permission("purchase_orders", "create")
@blp.arguments(SupplierQuery, location="query")
@blp.response(200, page_of(SupplierChoice))
def list_suppliers(query):
    """Active suppliers to choose from. Needs no right to the supplier list itself."""
    return service.list_suppliers(g.tenant, query)


@blp.get("/<uuid:order_id>")
@require_permission("purchase_orders", "view")
@blp.response(200, data_of(OrderDetail))
def get_order(order_id):
    return {"data": service.get_order(g.tenant, order_id)}


@blp.put("/<uuid:order_id>")
@require_permission("purchase_orders", "edit")
@blp.arguments(OrderUpdate)
@blp.response(200, data_of(OrderDetail))
def update_order(data, order_id):
    """The items sent replace the items stored."""
    return {"data": service.save_order(g.tenant, order_id, data)}


@blp.post("/<uuid:order_id>/submit")
@require_permission("purchase_orders", "submit")
@blp.arguments(SubmitInput)
@blp.response(200, data_of(OrderDetail))
def submit(data, order_id):
    return {"data": service.submit(g.tenant, order_id, data["row_version"])}


@blp.post("/<uuid:order_id>/resubmit")
@require_permission("purchase_orders", "submit")
@blp.arguments(SubmitInput)
@blp.response(200, data_of(OrderDetail))
def resubmit(data, order_id):
    """After a return. The same as submit."""
    return {"data": service.submit(g.tenant, order_id, data["row_version"])}


@blp.post("/<uuid:order_id>/issue")
@require_permission("purchase_orders", "issue")
@blp.arguments(SubmitInput)
@blp.response(200, data_of(OrderDetail))
def issue(data, order_id):
    return {"data": service.issue(g.tenant, order_id, data["row_version"])}


@blp.post("/<uuid:order_id>/revise")
@require_permission("purchase_orders", "edit")
@blp.arguments(ReviseInput)
@blp.response(200, data_of(OrderDetail))
def revise(data, order_id):
    """Opens an issued order for a change. The issued revision stays valid meanwhile."""
    return {"data": service.revise(g.tenant, order_id, **data)}


@blp.post("/<uuid:order_id>/cancel")
@require_permission("purchase_orders", "cancel")
@blp.arguments(CancelInput)
@blp.response(200, data_of(OrderDetail))
def cancel(data, order_id):
    return {"data": service.cancel(g.tenant, order_id, **data)}
