from flask import g
from flask_smorest import Blueprint

from app.common.schemas import data_of, page_of
from app.core.authorization import require_permission
from app.core.tenant_management.context import require_company
from app.modules.cost_centres import service
from app.modules.cost_centres.schemas import (
    CostCentreCreate, CostCentreOutput, CostCentreQuery, CostCentreUpdate,
)

blp = Blueprint("cost_centres", __name__, url_prefix="/api/cost-centres",
                description="CC codes of the selected company and its projects")


@blp.get("")
@require_company
@blp.arguments(CostCentreQuery, location="query")
@blp.response(200, page_of(CostCentreOutput))
def list_cost_centres(query):
    """Members see the ones they can use. For a requisition form, send project_id,
    include_company_wide=true and is_active=true."""
    return service.list_cost_centres(g.tenant, query)


@blp.post("")
@require_permission("cost_centres", "create")
@blp.arguments(CostCentreCreate)
@blp.response(201, data_of(CostCentreOutput))
def create_cost_centre(data):
    return {"data": service.create_cost_centre(g.tenant, data)}


@blp.get("/<uuid:cost_centre_id>")
@require_company
@blp.response(200, data_of(CostCentreOutput))
def get_cost_centre(cost_centre_id):
    return {"data": service.get_cost_centre(g.tenant, cost_centre_id)}


@blp.put("/<uuid:cost_centre_id>")
@require_permission("cost_centres", "edit")
@blp.arguments(CostCentreUpdate)
@blp.response(200, data_of(CostCentreOutput))
def update_cost_centre(data, cost_centre_id):
    return {"data": service.update_cost_centre(g.tenant, cost_centre_id, data)}


@blp.post("/<uuid:cost_centre_id>/activate")
@require_permission("cost_centres", "edit")
@blp.response(200, data_of(CostCentreOutput))
def activate(cost_centre_id):
    return {"data": service.set_active(g.tenant, cost_centre_id, True)}


@blp.post("/<uuid:cost_centre_id>/deactivate")
@require_permission("cost_centres", "edit")
@blp.response(200, data_of(CostCentreOutput))
def deactivate(cost_centre_id):
    """It can no longer be chosen. Existing documents keep it."""
    return {"data": service.set_active(g.tenant, cost_centre_id, False)}
