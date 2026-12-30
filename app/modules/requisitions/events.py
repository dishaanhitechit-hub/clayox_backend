"""Registers requisitions with the Document Engine."""
from app.core.authorization import allows
from app.core.document_engine.registry import DocumentType, register
from app.core.document_engine.statuses import APPROVED
from app.models.document import Document
from app.modules.requisitions import repository
from app.modules.requisitions.constants import (
    CONVERTIBLE, DOC_TYPE, FULLY_CONVERTED, PARTIALLY_CONVERTED,
)


def _snapshot(document: Document) -> dict:
    row = repository.content(document.id)
    return {
        "requisition_date": row.requisition_date, "required_date": row.required_date,
        "department_id": document.department_id, "cost_centre_id": row.cost_centre_id,
        "cost_centre": row.cost_centre and row.cost_centre.code, "priority": row.priority,
        "purpose": row.purpose, "remarks": row.remarks,
        "items": [{
            "id": item.id, "product_id": item.product_id, "product_code": item.product.code,
            "product_name": item.product.name, "description": item.description,
            "specification": item.specification, "quantity": item.quantity,
            "unit_id": item.unit_id, "unit": item.unit.code,
            "est_unit_price": item.est_unit_price, "tax_rate": item.tax_rate,
            "subtotal": item.subtotal, "tax_amount": item.tax_amount, "total": item.total,
        } for item in row.items],
    }


def _actions(tenant, document: Document) -> list[str]:
    possible = document.status in CONVERTIBLE
    return ["convert"] if possible and allows(
        tenant, "purchase_orders", "create", document.project_id) else []


register(DocumentType(
    code=DOC_TYPE, module="requisitions", label="Material Requisition", number_prefix="REQ",
    snapshot=_snapshot,
    amount=lambda document: sum(item.total for item in repository.content(document.id).items),
    title=lambda document: repository.content(document.id).purpose,
    significant_fields=frozenset({
        "items.product_id", "items.quantity", "items.unit_id", "items.est_unit_price",
        "items.tax_rate", "items.specification", "cost_centre_id", "department_id"}),
    # Moved by purchase orders, in requisitions.service.ordered_quantity_changed().
    extra_transitions={
        APPROVED: {PARTIALLY_CONVERTED, FULLY_CONVERTED},
        PARTIALLY_CONVERTED: {APPROVED, FULLY_CONVERTED},
        FULLY_CONVERTED: {APPROVED, PARTIALLY_CONVERTED},
    },
    extra_actions=_actions,
))
