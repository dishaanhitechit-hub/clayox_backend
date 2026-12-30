from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.core.authorization import limit_to_projects
from app.core.tenant_management.context import Tenant
from app.extensions import db
from app.models.document import Document
from app.models.purchase_order import PurchaseOrderItem, RequisitionAllocation
from app.models.requisition import Requisition, RequisitionItem


def totals(tenant: Tenant, doc_type: str, module: str, project_id) -> dict:
    """{status: (count, amount)} of what the user may view."""
    statement = select(Document.status, func.count(), func.sum(Document.amount)).where(
        Document.company_id == tenant.company.id, Document.doc_type == doc_type
    ).group_by(Document.status)
    statement = limit_to_projects(statement, Document.project_id, tenant, module)
    if project_id:
        statement = statement.where(Document.project_id == project_id)
    return {status: (count, amount) for status, count, amount in db.session.execute(statement)}


def requisition_ids_of(order_id) -> list:
    return db.session.scalars(
        select(RequisitionItem.requisition_id).distinct()
        .join(RequisitionAllocation,
              RequisitionAllocation.requisition_item_id == RequisitionItem.id)
        .join(RequisitionAllocation.po_item)
        .where(PurchaseOrderItem.purchase_order_id == order_id)).all()


def requisitions(company_id, ids) -> list[Requisition]:
    return db.session.scalars(
        select(Requisition).join(Requisition.document)
        .options(joinedload(Requisition.document).joinedload(Document.project))
        .where(Requisition.company_id == company_id, Requisition.id.in_(ids))
        .order_by(Document.doc_number)).all()


def allocations(item_ids) -> list[tuple]:
    """(requisition line, allocation, order document)"""
    return db.session.execute(
        select(RequisitionAllocation.requisition_item_id, RequisitionAllocation, Document)
        .join(RequisitionAllocation.po_item)
        .join(Document, Document.id == PurchaseOrderItem.purchase_order_id)
        .options(joinedload(Document.project), joinedload(RequisitionAllocation.po_item))
        .where(RequisitionAllocation.requisition_item_id.in_(item_ids))
        .order_by(Document.created_at, Document.id)).all()
