from flask import g
from flask_smorest import Blueprint

from app.common.schemas import data_of, page_of
from app.core.authorization import require_permission
from app.modules.requisitions import service
from app.modules.requisitions.schemas import (
    CancelInput, ConvertibleItem, RequisitionCreate, RequisitionDetail, RequisitionOutput,
    RequisitionQuery, RequisitionUpdate, SubmitInput,
)

blp = Blueprint("requisitions", __name__, url_prefix="/api/requisitions",
                description="Material requisitions")


@blp.get("")
@require_permission("requisitions", "view")
@blp.arguments(RequisitionQuery, location="query")
@blp.response(200, page_of(RequisitionOutput))
def list_requisitions(query):
    return service.list_requisitions(g.tenant, query)


@blp.post("")
@require_permission("requisitions", "create")
@blp.arguments(RequisitionCreate)
@blp.response(201, data_of(RequisitionDetail))
def create_requisition(data):
    """Saves a draft. Send an Idempotency-Key header, so that a retry creates nothing new."""
    return {"data": service.create_requisition(g.tenant, data)}


@blp.get("/<uuid:requisition_id>")
@require_permission("requisitions", "view")
@blp.response(200, data_of(RequisitionDetail))
def get_requisition(requisition_id):
    return {"data": service.get_requisition(g.tenant, requisition_id)}


@blp.put("/<uuid:requisition_id>")
@require_permission("requisitions", "edit")
@blp.arguments(RequisitionUpdate)
@blp.response(200, data_of(RequisitionDetail))
def update_requisition(data, requisition_id):
    """The items sent replace the items stored."""
    return {"data": service.save_requisition(g.tenant, requisition_id, data)}


@blp.post("/<uuid:requisition_id>/submit")
@require_permission("requisitions", "submit")
@blp.arguments(SubmitInput)
@blp.response(200, data_of(RequisitionDetail))
def submit(data, requisition_id):
    return {"data": service.submit(g.tenant, requisition_id, data["row_version"])}


@blp.post("/<uuid:requisition_id>/resubmit")
@require_permission("requisitions", "submit")
@blp.arguments(SubmitInput)
@blp.response(200, data_of(RequisitionDetail))
def resubmit(data, requisition_id):
    """After a return. The same as submit."""
    return {"data": service.submit(g.tenant, requisition_id, data["row_version"])}


@blp.post("/<uuid:requisition_id>/cancel")
@require_permission("requisitions", "cancel")
@blp.arguments(CancelInput)
@blp.response(200, data_of(RequisitionDetail))
def cancel(data, requisition_id):
    return {"data": service.cancel(g.tenant, requisition_id, **data)}


@blp.get("/<uuid:requisition_id>/convertible-items")
@require_permission("requisitions", "view")
@blp.response(200, data_of(ConvertibleItem, many=True))
def convertible_items(requisition_id):
    """Lines that can still be ordered, with their balance."""
    return {"data": service.convertible_items(g.tenant, requisition_id)}
