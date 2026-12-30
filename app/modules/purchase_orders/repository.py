from sqlalchemy import or_, select
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from app.core.authorization import limit_to_projects
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.document import Document
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem, RequisitionAllocation
from app.models.requisition import RequisitionItem
from app.models.supplier import Supplier


def _with_document():
    document = contains_eager(PurchaseOrder.document)
    return (select(PurchaseOrder).join(PurchaseOrder.document).join(PurchaseOrder.supplier)
            .options(document.joinedload(Document.project),
                     document.joinedload(Document.created_by),
                     contains_eager(PurchaseOrder.supplier)))


def search(tenant: Tenant, query: dict):
    statement = _with_document().where(
        PurchaseOrder.company_id == tenant.company.id
    ).order_by(Document.created_at.desc(), Document.id)
    statement = limit_to_projects(statement, Document.project_id, tenant, "purchase_orders")
    if query["q"]:
        statement = statement.where(or_(
            Document.doc_number.icontains(query["q"], autoescape=True),
            Supplier.name.icontains(query["q"], autoescape=True)))
    for name in ("status", "project_id"):
        if query[name]:
            statement = statement.where(getattr(Document, name) == query[name])
    if query["supplier_id"]:
        statement = statement.where(PurchaseOrder.supplier_id == query["supplier_id"])
    if query["requisition_id"]:
        statement = statement.where(PurchaseOrder.id.in_(
            select(PurchaseOrderItem.purchase_order_id)
            .join(PurchaseOrderItem.allocation).join(RequisitionAllocation.requisition_item)
            .where(RequisitionItem.requisition_id == query["requisition_id"])))
    if query["mine"]:
        statement = statement.where(Document.created_by_id == tenant.user.id)
    return statement


def by_id(company_id, order_id) -> PurchaseOrder | None:
    items = selectinload(PurchaseOrder.items)
    return db.session.scalar(_with_document().options(
        items.joinedload(PurchaseOrderItem.product), items.joinedload(PurchaseOrderItem.unit),
        items.joinedload(PurchaseOrderItem.allocation)
             .joinedload(RequisitionAllocation.requisition_item),
    ).where(PurchaseOrder.company_id == company_id, PurchaseOrder.id == order_id))


def content(order_id) -> PurchaseOrder | None:
    return db.session.get(PurchaseOrder, order_id)


def documents(company_id, ids) -> dict:
    return {row.id: row for row in db.session.scalars(select(Document).options(
        joinedload(Document.project)
    ).where(Document.company_id == company_id, Document.id.in_(ids)))}
