from flask import g
from flask_smorest import Blueprint

from app.common.schemas import data_of
from app.core.tenant_management.context import require_company
from app.modules.procurement import service
from app.modules.procurement.schemas import DashboardOutput, DashboardQuery, TracedRequisition

blp = Blueprint("procurement", __name__, url_prefix="/api/procurement",
                description="Overview of requisitions and purchase orders")


@blp.get("/dashboard")
@require_company
@blp.arguments(DashboardQuery, location="query")
@blp.response(200, data_of(DashboardOutput))
def dashboard(query):
    """Counts and amounts of the documents this user may view."""
    return {"data": service.dashboard(g.tenant, query["project_id"])}


@blp.get("/traceability/<uuid:document_id>")
@require_company
@blp.response(200, data_of(TracedRequisition, many=True))
def traceability(document_id):
    """Which orders came from a requisition, or which requisitions are behind an order."""
    return {"data": service.trace(g.tenant, document_id)}
