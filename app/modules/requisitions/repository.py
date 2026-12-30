from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from app.core.authorization import limit_to_projects
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.document import Document
from app.models.purchase_order import PurchaseOrderItem, RequisitionAllocation
from app.models.requisition import Requisition, RequisitionItem
from app.modules.requisitions.constants import CONVERTIBLE


def _with_document():
    document = contains_eager(Requisition.document)
    return select(Requisition).join(Requisition.document).options(
        document.joinedload(Document.project), document.joinedload(Document.created_by),
        joinedload(Requisition.cost_centre))


def search(tenant: Tenant, query: dict):
    statement = _with_document().where(
        Requisition.company_id == tenant.company.id
    ).order_by(Document.created_at.desc(), Document.id)
    statement = limit_to_projects(statement, Document.project_id, tenant, "requisitions")
    if query["q"]:
        statement = statement.where(or_(
            Document.doc_number.icontains(query["q"], autoescape=True),
            Document.title.icontains(query["q"], autoescape=True)))
    for name in ("status", "project_id", "department_id"):
        if query[name]:
            statement = statement.where(getattr(Document, name) == query[name])
    if query["cost_centre_id"]:
        statement = statement.where(Requisition.cost_centre_id == query["cost_centre_id"])
    if query["priority"]:
        statement = statement.where(Requisition.priority == query["priority"])
    if query["mine"]:
        statement = statement.where(Document.created_by_id == tenant.user.id)
    if query["convertible"]:
        statement = statement.where(Document.status.in_(CONVERTIBLE))
    return statement


def by_id(company_id, requisition_id) -> Requisition | None:
    items = selectinload(Requisition.items)
    return db.session.scalar(_with_document().options(
        items.joinedload(RequisitionItem.product), items.joinedload(RequisitionItem.unit),
    ).where(Requisition.company_id == company_id, Requisition.id == requisition_id))


def content(requisition_id) -> Requisition | None:
    return db.session.get(Requisition, requisition_id)


def items(company_id, item_ids) -> list[RequisitionItem]:
    return db.session.scalars(select(RequisitionItem).where(
        RequisitionItem.company_id == company_id, RequisitionItem.id.in_(item_ids))).all()


def held(item_ids, except_order_id=None) -> dict:
    """Quantity on purchase orders, from their first draft, per requisition line."""
    statement = select(
        RequisitionAllocation.requisition_item_id, func.sum(RequisitionAllocation.quantity)
    ).where(
        RequisitionAllocation.requisition_item_id.in_(item_ids),
        RequisitionAllocation.status == "ACTIVE",
    ).group_by(RequisitionAllocation.requisition_item_id)
    if except_order_id:
        statement = statement.join(RequisitionAllocation.po_item).where(
            PurchaseOrderItem.purchase_order_id != except_order_id)
    found = dict(db.session.execute(statement).all())
    return {item_id: found.get(item_id, Decimal("0.000")) for item_id in item_ids}
