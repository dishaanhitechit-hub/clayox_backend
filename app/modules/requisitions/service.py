import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.common.errors import Conflict, NotFound, ValidationError
from app.common.money import LARGEST, percent_of, rounded
from app.common.records import assign, check_version, paginate
from app.core.approval_engine import service as approvals
from app.core.authorization import allows, check_project
from app.core.document_engine import service as documents
from app.core.document_engine.statuses import APPROVED, CANCELLED
from app.core.idempotency import once
from app.core.tenant_management.context import Tenant, today_in
from app.extensions import db
from app.models.document import Document
from app.models.requisition import Requisition, RequisitionItem
from app.modules.cost_centres import service as cost_centres
from app.modules.departments import service as departments
from app.modules.products import service as products
from app.modules.requisitions import repository
from app.modules.requisitions.constants import (
    CONVERTIBLE, DOC_TYPE, FULLY_CONVERTED, PARTIALLY_CONVERTED,
)

HEADER = ("cost_centre_id", "required_date", "priority", "purpose", "remarks")


# ---- reading

def list_requisitions(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant, query), query)


def get_requisition(tenant: Tenant, requisition_id) -> dict:
    row = repository.by_id(tenant.company.id, requisition_id)
    if row is None:
        raise NotFound
    check_project(tenant, "requisitions", "view", row.document.project_id)
    names = ("document", "requisition_date", "required_date", "priority", "purpose",
             "cost_centre", "remarks")
    return {name: getattr(row, name) for name in names} | {
        "items": _with_balance(row.items),
        **{name: sum((getattr(item, name) for item in row.items), Decimal("0.00"))
           for name in ("subtotal", "tax_amount", "total")},
    }


def convertible_items(tenant: Tenant, requisition_id) -> list[dict]:
    """The lines a buyer can still order. Empty unless the requisition is approved."""
    found = get_requisition(tenant, requisition_id)
    if found["document"].status not in CONVERTIBLE:
        return []
    return [item for item in found["items"] if item["balance"] > 0]


def _with_balance(items: list[RequisitionItem]) -> list[dict]:
    held = repository.held([item.id for item in items])
    names = ("id", "line_no", "product_id", "product", "description", "specification", "unit_id",
             "unit", "quantity", "est_unit_price", "tax_rate", "subtotal", "tax_amount", "total")
    return [{name: getattr(item, name) for name in names} | {
        "ordered_quantity": held[item.id], "balance": item.quantity - held[item.id],
    } for item in items]


# ---- writing

def create_requisition(tenant: Tenant, data: dict) -> dict:
    _check(tenant, "create", data["project_id"])

    def create():
        return documents.create(tenant, DOC_TYPE, data["project_id"],
                                lambda document: _fill(tenant, document, data)).id

    requisition_id = once(tenant, "requisition.create", create)
    db.session.commit()
    return get_requisition(tenant, requisition_id)


def save_requisition(tenant: Tenant, requisition_id, data: dict) -> dict:
    document = _open(tenant, requisition_id, "edit")
    documents.save(tenant, document, data["row_version"],
                   lambda locked: _fill(tenant, locked, data))
    db.session.commit()
    return get_requisition(tenant, requisition_id)


def submit(tenant: Tenant, requisition_id, row_version: int) -> dict:
    """The first time, or again after it was returned."""
    document = _open(tenant, requisition_id, "submit")
    _check_complete(tenant, document)
    approvals.submit(tenant, document, row_version)
    db.session.commit()
    return get_requisition(tenant, requisition_id)


def cancel(tenant: Tenant, requisition_id, row_version: int, remarks: str) -> dict:
    document = _open(tenant, requisition_id, "cancel")
    if document.status in (PARTIALLY_CONVERTED, FULLY_CONVERTED):
        raise Conflict("Purchase orders were made from this requisition. Cancel them first.",
                       code="ALREADY_ORDERED")
    check_version(document, row_version)
    documents.transition(tenant, document, CANCELLED, remarks=remarks)
    db.session.commit()
    return get_requisition(tenant, requisition_id)


def _open(tenant: Tenant, requisition_id, action: str) -> Document:
    """The project comes from the stored document, never from the request."""
    document = documents.lock(tenant, requisition_id, DOC_TYPE)
    _check(tenant, action, document.project_id)
    return document


def _check(tenant: Tenant, action: str, project_id) -> None:
    # Every change answers with the requisition, so the right to view is needed too.
    check_project(tenant, "requisitions", "view", project_id)
    check_project(tenant, "requisitions", action, project_id)


def _fill(tenant: Tenant, document: Document, data: dict) -> None:
    company_id = tenant.company.id
    row = repository.content(document.id)
    if row is None:
        row = Requisition(id=document.id, company_id=company_id,
                          requisition_date=today_in(tenant.company), priority="NORMAL")
        db.session.add(row)
    if data["department_id"] and data["department_id"] != document.department_id:
        departments.require_active(company_id, data["department_id"])
    if data["cost_centre_id"] and data["cost_centre_id"] != row.cost_centre_id:
        cost_centres.require_usable(company_id, data["cost_centre_id"], document.project_id)
    items = _items(company_id, row, data["items"])
    document.department_id = data["department_id"]
    assign(row, data, HEADER)
    row.items = items
    db.session.flush()


def _items(company_id, row: Requisition, lines: list[dict]) -> list[RequisitionItem]:
    existing = {item.id: item for item in row.items}
    items = []
    for number, line in enumerate(lines, 1):
        path = f"items.{number - 1}"
        item = existing.pop(line["id"], None) if line["id"] else RequisitionItem(
            id=uuid.uuid4(), company_id=company_id)
        if item is None:
            raise ValidationError(fields={f"{path}.id": ["Not a line of this requisition."]})
        if line["product_id"] != item.product_id:
            item.product = products.require_active(company_id, line["product_id"],
                                                   f"{path}.product_id")
        unit_id = line["unit_id"] or item.product.unit_id
        if unit_id != item.unit_id:
            item.unit = products.require_unit(company_id, unit_id, f"{path}.unit_id")
        rate = item.product.gst_rate if line["tax_rate"] is None else line["tax_rate"]
        assign(item, line, ("description", "specification", "quantity", "est_unit_price"))
        item.line_no, item.tax_rate = number, rate
        # All amounts are calculated here. Totals sent by an app are refused.
        item.subtotal = rounded(line["quantity"] * line["est_unit_price"])
        item.tax_amount = percent_of(item.subtotal, rate)
        item.total = item.subtotal + item.tax_amount
        if item.total > LARGEST:
            raise ValidationError(fields={f"{path}.quantity": ["This amount is too large."]})
        items.append(item)
    if sum(item.total for item in items) > LARGEST:
        raise ValidationError(fields={"items": ["The total is too large."]})
    return items


def _check_complete(tenant: Tenant, document: Document) -> None:
    row = repository.content(document.id)
    problems = {}
    if not row.items:
        problems["items"] = ["Add at least one item."]
    if row.required_date is None:
        problems["required_date"] = ["This field is required."]
    elif row.required_date < today_in(tenant.company):
        problems["required_date"] = ["This date is in the past."]
    if row.cost_centre_id is None:
        problems["cost_centre_id"] = ["This field is required."]
    if problems:
        raise ValidationError(fields=problems)
    # They may have been deactivated since the draft was saved.
    cost_centres.require_usable(tenant.company.id, row.cost_centre_id, document.project_id)
    for number, item in enumerate(row.items):
        products.require_active(tenant.company.id, item.product_id, f"items.{number}.product_id")


# ---- for purchase orders

@dataclass(frozen=True)
class Source:
    item: RequisitionItem
    document: Document


def lock_sources(tenant: Tenant, item_ids) -> dict:
    """The requisition lines behind an order. Until commit, nobody else can order from
    these requisitions. Always locked in the same order, so two buyers never block
    each other for good."""
    items = repository.items(tenant.company.id, item_ids)
    locked = {requisition_id: documents.lock(tenant, requisition_id, DOC_TYPE)
              for requisition_id in sorted({item.requisition_id for item in items})}
    return {item.id: Source(item, locked[item.requisition_id]) for item in items}


def may_order_from(tenant: Tenant, source: Source) -> bool:
    return allows(tenant, "requisitions", "view", source.document.project_id)


def held_by_other_orders(item_ids, order_id=None) -> dict:
    return repository.held(item_ids, order_id)


def ordered_quantity_changed(tenant: Tenant, requisitions: list[Document], order: Document,
                             event_type: str) -> None:
    """Sets the status that fits what is on order now, and records why."""
    for document in requisitions:
        items = repository.content(document.id).items
        held = repository.held([item.id for item in items])
        if not any(held.values()):
            status = APPROVED
        elif all(held[item.id] >= item.quantity for item in items):
            status = FULLY_CONVERTED
        else:
            status = PARTIALLY_CONVERTED
        details = {"purchase_order_id": str(order.id), "purchase_order": order.doc_number}
        if status == document.status:
            documents.record_event(tenant, document, event_type, details=details)
        else:
            documents.transition(tenant, document, status, event_type=event_type,
                                 details=details)
