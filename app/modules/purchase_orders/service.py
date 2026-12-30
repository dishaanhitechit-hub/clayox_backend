"""Orders are always made from approved requisitions.

Quantity is held from the first draft. When an order that the supplier already has
is being changed, it holds the larger of the old and the new quantity: the old one
stays valid until the change is approved and issued.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from flask import g

from app.common.errors import Conflict, NotFound, PermissionDenied, ValidationError
from app.common.money import LARGEST, percent_of, rounded
from app.common.records import assign, check_version, paginate
from app.core.approval_engine import service as approvals
from app.core.authorization import allows_somewhere, check_project
from app.core.document_engine import service as documents
from app.core.document_engine.statuses import APPROVED, CANCELLED, REJECTED
from app.core.idempotency import once
from app.core.tenant_management.context import Tenant, today_in
from app.extensions import db
from app.models.document import Document
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem, RequisitionAllocation
from app.modules.purchase_orders import repository
from app.modules.purchase_orders.constants import DOC_TYPE, ISSUED, REVISING
from app.modules.requisitions import service as requisitions
from app.modules.requisitions.constants import CONVERTIBLE, FULLY_CONVERTED
from app.modules.suppliers import service as suppliers

HEADER = ("payment_terms", "delivery_terms", "delivery_address", "expected_delivery", "remarks")
AMOUNTS = ("taxable", "cgst", "sgst", "igst", "total")


# ---- reading

def list_orders(tenant: Tenant, query: dict) -> dict:
    return paginate(repository.search(tenant, query), query)


def list_suppliers(tenant: Tenant, query: dict) -> dict:
    """What a buyer needs to choose one. Suppliers belong to the whole company, so
    there is no project to check: the right to write orders in any project is enough."""
    g.project_checked = True
    if not any(allows_somewhere(tenant, "purchase_orders", action)
               for action in ("create", "edit")):
        raise PermissionDenied
    return suppliers.list_suppliers(tenant, query | {"is_active": True})


def get_order(tenant: Tenant, order_id) -> dict:
    row = repository.by_id(tenant.company.id, order_id)
    if row is None:
        raise NotFound
    check_project(tenant, "purchase_orders", "view", row.document.project_id)
    sources = [item.allocation.requisition_item for item in row.items]
    held = requisitions.held_by_other_orders([source.id for source in sources], row.id)
    numbers = repository.documents(tenant.company.id, {s.requisition_id for s in sources})
    names = ("document", "supplier", "order_date", "issued_revision_no", "issued_at",
             "supplier_state", "place_of_supply", *HEADER)
    line = ("id", "line_no", "product_id", "product", "description", "specification", "unit_id",
            "unit", "quantity", "issued_quantity", "unit_price", "discount", "gst_rate", *AMOUNTS)
    return {name: getattr(row, name) for name in names} | {
        **{name: sum((getattr(item, name) for item in row.items), Decimal("0.00"))
           for name in AMOUNTS},
        "items": [{name: getattr(item, name) for name in line} | {
            "requisition_item_id": source.id, "requisition_id": source.requisition_id,
            "requisition_number": numbers[source.requisition_id].doc_number,
            "available_quantity": source.quantity - held[source.id],
        } for item, source in zip(row.items, sources)],
    }


# ---- writing

def create_order(tenant: Tenant, data: dict) -> dict:
    order_id = once(tenant, "purchase_order.create", lambda: _create(tenant, data))
    db.session.commit()
    return get_order(tenant, order_id)


def _create(tenant: Tenant, data: dict):
    sources = _sources(tenant, data["items"])
    origin = [source.document for source in sources.values()]
    if len({document.project_id for document in origin}) > 1:
        raise ValidationError(fields={"items": ["All items must be for the same project."]})
    _check(tenant, "create", origin[0].project_id)
    departments = {document.department_id for document in origin}
    document = documents.create(
        tenant, DOC_TYPE, origin[0].project_id,
        lambda new: _fill(tenant, new, data, sources),
        department_id=departments.pop() if len(departments) == 1 else None)
    _update_requisitions(tenant, document, {}, sources, "DOCUMENT_CONVERTED")
    return document.id


def save_order(tenant: Tenant, order_id, data: dict) -> dict:
    document = _open(tenant, order_id, "edit")
    order = repository.content(document.id)
    before = _held(order)
    sources = _sources(tenant, data["items"], order)

    def apply(locked):
        for number, line in enumerate(data["items"]):
            source = sources[line["requisition_item_id"]]
            if source.document.project_id != locked.project_id:
                raise ValidationError(fields={f"items.{number}.requisition_item_id": [
                    "This requisition is for another project."]})
        _fill(tenant, locked, data, sources)

    documents.save(tenant, document, data["row_version"], apply)
    _update_requisitions(tenant, document, before, sources, "CONVERSION_CHANGED")
    db.session.commit()
    return get_order(tenant, order_id)


def submit(tenant: Tenant, order_id, row_version: int) -> dict:
    document = _open(tenant, order_id, "submit")
    order = repository.content(document.id)
    suppliers.require_active(tenant.company.id, order.supplier_id)
    if order.expected_delivery is None:
        raise ValidationError(fields={"expected_delivery": ["This field is required."]})
    approvals.submit(tenant, document, row_version)
    db.session.commit()
    return get_order(tenant, order_id)


def issue(tenant: Tenant, order_id, row_version: int) -> dict:
    """From now on the supplier has this revision, and it holds exactly its quantities."""
    document = _open(tenant, order_id, "issue")
    check_version(document, row_version)
    if document.status != APPROVED:
        raise Conflict("Only an approved order can be issued.", code="STATUS_NOT_ALLOWED")
    order = repository.content(document.id)
    suppliers.require_active(tenant.company.id, order.supplier_id)
    before = _held(order)
    sources = requisitions.lock_sources(tenant, before)
    for item in order.items:
        item.issued_quantity = item.allocation.quantity = item.quantity
        item.allocation.status = "ACTIVE" if item.quantity else "RELEASED"
    order.issued_revision_no, order.issued_at = document.current_revision, datetime.now(UTC)
    documents.transition(tenant, document, ISSUED, event_type="DOCUMENT_ISSUED",
                         details={"supplier": order.supplier.name})
    _update_requisitions(tenant, document, before, sources, "CONVERSION_CHANGED")
    db.session.commit()
    return get_order(tenant, order_id)


def revise(tenant: Tenant, order_id, row_version: int, remarks: str) -> dict:
    """Change an issued order. It needs approval and issuing again. If an earlier change
    was rejected, the issued order still stands, so another change can be made."""
    document = _open(tenant, order_id, "edit")
    check_version(document, row_version)
    issued = repository.content(document.id).issued_revision_no is not None
    if not (document.status == ISSUED or (document.status == REJECTED and issued)):
        raise Conflict("Only an issued order can be changed this way.",
                       code="STATUS_NOT_ALLOWED")
    documents.transition(tenant, document, REVISING, event_type="DOCUMENT_REVISING",
                         remarks=remarks)
    db.session.commit()
    return get_order(tenant, order_id)


def cancel(tenant: Tenant, order_id, row_version: int, remarks: str) -> dict:
    """Frees the quantities, so that they can be ordered again."""
    document = _open(tenant, order_id, "cancel")
    check_version(document, row_version)
    documents.transition(tenant, document, CANCELLED, remarks=remarks)
    _release(tenant, document)
    db.session.commit()
    return get_order(tenant, order_id)


def on_rejected(tenant: Tenant, document: Document) -> None:
    """A rejected new order frees its quantities. After a rejected change, the supplier
    still has the issued order, so its quantities stay held."""
    if repository.content(document.id).issued_revision_no is None:
        _release(tenant, document)


# ---- internal

def _open(tenant: Tenant, order_id, action: str) -> Document:
    document = documents.lock(tenant, order_id, DOC_TYPE)
    _check(tenant, action, document.project_id)
    return document


def _check(tenant: Tenant, action: str, project_id) -> None:
    # Every change answers with the order, so the right to view is needed too.
    check_project(tenant, "purchase_orders", "view", project_id)
    check_project(tenant, "purchase_orders", action, project_id)


def _sources(tenant: Tenant, lines: list[dict], order: PurchaseOrder | None = None) -> dict:
    """Locks the requisitions behind the old and new lines, and checks the new ones."""
    current = {item.allocation.requisition_item_id for item in order.items} if order else set()
    wanted = [line["requisition_item_id"] for line in lines]
    sources = requisitions.lock_sources(tenant, {*wanted, *current})
    for number, item_id in enumerate(wanted):
        path = f"items.{number}.requisition_item_id"
        source = sources.get(item_id)
        if source is None or not requisitions.may_order_from(tenant, source):
            raise ValidationError(fields={path: ["Not found."]})
        if item_id in wanted[:number]:
            raise ValidationError(fields={path: ["This line is already in the order."]})
        if item_id not in current and source.document.status not in (
                *CONVERTIBLE, FULLY_CONVERTED):
            raise Conflict(f"{source.document.doc_number} is not approved.",
                           code="REQUISITION_NOT_APPROVED")
    return sources


def _fill(tenant: Tenant, document: Document, data: dict, sources: dict) -> None:
    order = repository.content(document.id)
    if order is None:
        order = PurchaseOrder(id=document.id, company_id=tenant.company.id,
                              order_date=today_in(tenant.company))
        supplier = suppliers.require_active(tenant.company.id, data["supplier_id"])
        data = data | {"payment_terms": data["payment_terms"] or supplier.payment_terms}
    elif data["supplier_id"] != order.supplier_id:
        if order.issued_revision_no is not None:
            raise ValidationError(fields={"supplier_id": [
                "This order was already issued. Cancel it to order from another supplier."]})
        supplier = suppliers.require_active(tenant.company.id, data["supplier_id"])
    else:
        supplier = order.supplier
    place = data["place_of_supply"] or (tenant.company.gstin or "")[:2]
    if not supplier.state_code:
        raise ValidationError(fields={"supplier_id": [
            "This supplier has no GST state. Add it to the supplier first."]})
    if not place:
        raise ValidationError(fields={"place_of_supply": ["This field is required."]})
    items = _items(order, data["items"], sources, same_state=place == supplier.state_code)
    order.supplier, order.supplier_state, order.place_of_supply = (
        supplier, supplier.state_code, place)
    assign(order, data, HEADER)
    order.items = items
    db.session.add(order)
    db.session.flush()


def _items(order: PurchaseOrder, lines: list[dict], sources: dict, *,
           same_state: bool) -> list[PurchaseOrderItem]:
    existing = {item.allocation.requisition_item_id: item for item in order.items}
    held = requisitions.held_by_other_orders(list(sources), order.id)
    items, too_much = [], {}
    for number, line in enumerate(lines, 1):
        path = f"items.{number - 1}"
        source = sources[line["requisition_item_id"]].item
        item = existing.pop(source.id, None) or PurchaseOrderItem(
            id=uuid.uuid4(), company_id=order.company_id, product=source.product,
            unit=source.unit, allocation=RequisitionAllocation(
                company_id=order.company_id, requisition_item_id=source.id))
        if not line["quantity"] and item.issued_quantity is None:
            raise ValidationError(fields={f"{path}.quantity": ["Must be greater than 0."]})
        hold = max(line["quantity"], item.issued_quantity or Decimal(0))
        balance = source.quantity - held[source.id]
        if hold > balance:
            too_much[f"{path}.quantity"] = [
                f"Only {balance.normalize():f} {source.unit.code} can be ordered."]
        item.allocation.quantity, item.allocation.status = hold, "ACTIVE"
        item.line_no = number
        item.description = line["description"] or source.description
        item.specification = line["specification"] or source.specification
        assign(item, line, ("quantity", "unit_price"))
        item.discount = Decimal(line["discount"])
        item.gst_rate = source.tax_rate if line["gst_rate"] is None else line["gst_rate"]
        _calculate(item, path, same_state)
        items.append(item)
    if too_much:
        raise Conflict("The approved quantity is not enough.", code="QUANTITY_EXCEEDS_BALANCE",
                       fields=too_much)
    if any(item.issued_quantity is not None for item in existing.values()):
        raise ValidationError(fields={"items": [
            "The supplier already has this line. Set its quantity to 0 instead of removing it."]})
    if not any(item.quantity for item in items):
        raise ValidationError(fields={"items": ["Nothing is left to order. Cancel it instead."]})
    if sum(item.total for item in items) > LARGEST:
        raise ValidationError(fields={"items": ["The total is too large."]})
    return items


def _calculate(item: PurchaseOrderItem, path: str, same_state: bool) -> None:
    """GST is CGST + SGST inside one state, and IGST between two. Rounded per line."""
    gross = rounded(item.quantity * item.unit_price)
    if item.discount > gross:
        raise ValidationError(fields={f"{path}.discount": ["More than the price of the line."]})
    if gross > LARGEST:
        raise ValidationError(fields={f"{path}.quantity": ["This amount is too large."]})
    item.taxable = gross - item.discount
    zero = Decimal("0.00")
    half = percent_of(item.taxable, item.gst_rate / 2)
    whole = percent_of(item.taxable, item.gst_rate)
    item.cgst, item.sgst, item.igst = (half, half, zero) if same_state else (zero, zero, whole)
    item.total = item.taxable + item.cgst + item.sgst + item.igst


def _held(order: PurchaseOrder) -> dict:
    return {item.allocation.requisition_item_id: item.allocation.quantity
            for item in order.items if item.allocation.status == "ACTIVE"}


def _release(tenant: Tenant, document: Document) -> None:
    order = repository.content(document.id)
    before = _held(order)
    sources = requisitions.lock_sources(tenant, before)
    for item in order.items:
        item.allocation.status = "RELEASED"
    _update_requisitions(tenant, document, before, sources, "CONVERSION_CHANGED")


def _update_requisitions(tenant: Tenant, document: Document, before: dict, sources: dict,
                         event_type: str) -> None:
    db.session.flush()
    after = _held(repository.content(document.id))
    affected = {source.document.id: source.document for item_id, source in sources.items()
                if before.get(item_id, 0) != after.get(item_id, 0)}
    requisitions.ordered_quantity_changed(
        tenant, [affected[key] for key in sorted(affected)], document, event_type)
