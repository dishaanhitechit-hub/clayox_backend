"""An overview over requisitions and purchase orders. It only reads."""
from collections import defaultdict
from decimal import Decimal

from app.common.errors import NotFound
from app.core.authorization import allows
from app.core.document_engine import service as documents
from app.core.document_engine.statuses import APPROVED
from app.core.tenant_management.context import Tenant
from app.modules.procurement import repository
from app.modules.purchase_orders.constants import DOC_TYPE as PURCHASE_ORDER
from app.modules.requisitions.constants import CONVERTIBLE
from app.modules.requisitions.constants import DOC_TYPE as REQUISITION


def dashboard(tenant: Tenant, project_id) -> dict:
    wanted = repository.totals(tenant, REQUISITION, "requisitions", project_id)
    orders = repository.totals(tenant, PURCHASE_ORDER, "purchase_orders", project_id)

    def rows(totals):
        return [{"status": status, "count": count, "amount": amount}
                for status, (count, amount) in sorted(totals.items())]

    return {
        "currency": tenant.company.currency,
        "requisitions": rows(wanted), "purchase_orders": rows(orders),
        "requisitions_to_order": sum(wanted.get(s, (0,))[0] for s in CONVERTIBLE),
        "orders_to_issue": orders.get(APPROVED, (0,))[0],
    }


def trace(tenant: Tenant, document_id) -> list[dict]:
    """From a requisition to its orders, or from an order back to its requisitions."""
    document = documents.get_document(tenant, document_id)  # 404 unless visible
    if document.doc_type == REQUISITION:
        ids = [document.id]
    elif document.doc_type == PURCHASE_ORDER:
        ids = repository.requisition_ids_of(document.id)
    else:
        raise NotFound
    found = [row for row in repository.requisitions(tenant.company.id, ids)
             if _may_view(tenant, row.document)]
    orders = defaultdict(list)
    for item_id, allocation, order in repository.allocations(
            [item.id for row in found for item in row.items]):
        orders[item_id].append({
            "document": order if _may_view(tenant, order) else None,
            "held_quantity": allocation.quantity, "released": allocation.status == "RELEASED",
            "order_quantity": allocation.po_item.quantity})

    def item(row):
        held = sum((order["held_quantity"] for order in orders[row.id]
                    if not order["released"]), Decimal("0.000"))
        return {"id": row.id, "product": row.product, "unit": row.unit,
                "quantity": row.quantity, "ordered_quantity": held,
                "balance": row.quantity - held, "orders": orders[row.id]}

    return [{"document": row.document, "items": [item(line) for line in row.items]}
            for row in found]


def _may_view(tenant: Tenant, document) -> bool:
    return allows(tenant, document.module, "view", document.project_id)
