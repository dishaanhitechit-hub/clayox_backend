"""Registers purchase orders with the Document Engine."""
from app.core.authorization import allows
from app.core.document_engine.registry import DocumentType, Hooks, register
from app.core.document_engine.statuses import (
    APPROVED, CANCELLED, DRAFT, REJECTED, RETURNED, SUBMITTED,
)
from app.models.document import Document
from app.modules.purchase_orders import repository
from app.modules.purchase_orders.constants import DOC_TYPE, ISSUED, REVISING
from app.modules.purchase_orders.service import AMOUNTS, on_rejected


def _snapshot(document: Document) -> dict:
    row = repository.content(document.id)
    return {
        "order_date": row.order_date, "supplier_id": row.supplier_id,
        "supplier": {"code": row.supplier.code, "name": row.supplier.name,
                     "gstin": row.supplier.gstin, "address": row.supplier.address},
        "supplier_state": row.supplier_state, "place_of_supply": row.place_of_supply,
        "payment_terms": row.payment_terms, "delivery_terms": row.delivery_terms,
        "delivery_address": row.delivery_address, "expected_delivery": row.expected_delivery,
        "remarks": row.remarks,
        "items": [{
            "id": item.id, "requisition_item_id": item.allocation.requisition_item_id,
            "product_id": item.product_id, "product_code": item.product.code,
            "product_name": item.product.name, "description": item.description,
            "specification": item.specification, "unit": item.unit.code,
            "quantity": item.quantity, "unit_price": item.unit_price,
            "discount": item.discount, "gst_rate": item.gst_rate,
            **{name: getattr(item, name) for name in AMOUNTS},
        } for item in row.items],
    }


def _actions(tenant, document: Document) -> list[str]:
    issued = document.status == ISSUED or (
        document.status == REJECTED
        and repository.content(document.id).issued_revision_no is not None)
    candidates = [("submit", "submit", document.status == REVISING),
                  ("issue", "issue", document.status == APPROVED),
                  ("revise", "edit", issued)]
    return [name for name, permission, possible in candidates if possible
            and allows(tenant, "purchase_orders", permission, document.project_id)]


register(DocumentType(
    code=DOC_TYPE, module="purchase_orders", label="Purchase Order", number_prefix="PO",
    snapshot=_snapshot,
    amount=lambda document: sum(item.total for item in repository.content(document.id).items),
    title=lambda document: repository.content(document.id).supplier.name,
    significant_fields=frozenset({
        "supplier_id", "supplier_state", "place_of_supply", "payment_terms", "items.product_id",
        "items.quantity", "items.unit_price", "items.discount", "items.gst_rate",
        "items.specification"}),
    editable_statuses=frozenset({DRAFT, RETURNED, REVISING}),
    extra_transitions={
        APPROVED: {ISSUED},
        ISSUED: {REVISING, CANCELLED},
        REVISING: {SUBMITTED, CANCELLED},
        # Only after an issue, see service.revise().
        REJECTED: {REVISING},
    },
    extra_actions=_actions,
    hooks=Hooks(on_rejected=on_rejected),
))
