import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, ForeignKeyConstraint, Index, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import UUIDPrimaryKey
from app.models.cost_centre import CostCentre
from app.models.document import Document
from app.models.product import Product, Unit


class Requisition(db.Model):
    """A request to buy. Its number, status, project and total are in documents."""

    __tablename__ = "requisitions"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(["company_id", "id"], ["documents.company_id", "documents.id"]),
        ForeignKeyConstraint(
            ["company_id", "cost_centre_id"], ["cost_centres.company_id", "cost_centres.id"]
        ),
        CheckConstraint("priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name="priority"),
        Index(None, "cost_centre_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # the document's ID
    company_id: Mapped[uuid.UUID]
    requisition_date: Mapped[date]
    required_date: Mapped[date | None]
    cost_centre_id: Mapped[uuid.UUID | None] = mapped_column()
    priority: Mapped[str] = mapped_column(String(10))
    purpose: Mapped[str | None] = mapped_column(String(500))
    remarks: Mapped[str | None] = mapped_column(Text)

    document: Mapped[Document] = relationship(
        primaryjoin="Requisition.id == Document.id", foreign_keys=[id], viewonly=True
    )
    cost_centre: Mapped[CostCentre | None] = relationship(
        primaryjoin="Requisition.cost_centre_id == CostCentre.id", foreign_keys=[cost_centre_id]
    )
    items: Mapped[list["RequisitionItem"]] = relationship(
        order_by="RequisitionItem.line_no", cascade="all, delete-orphan",
        primaryjoin="Requisition.id == foreign(RequisitionItem.requisition_id)",
    )


class RequisitionItem(UUIDPrimaryKey, db.Model):
    __tablename__ = "requisition_items"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "requisition_id"], ["requisitions.company_id", "requisitions.id"]
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"], ["products.company_id", "products.id"]
        ),
        ForeignKeyConstraint(["company_id", "unit_id"], ["units.company_id", "units.id"]),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("est_unit_price >= 0", name="est_unit_price"),
        Index(None, "requisition_id"),
        Index(None, "product_id"),
    )

    company_id: Mapped[uuid.UUID]
    requisition_id: Mapped[uuid.UUID] = mapped_column()
    line_no: Mapped[int]
    product_id: Mapped[uuid.UUID] = mapped_column()
    description: Mapped[str | None] = mapped_column(String(500))
    specification: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3))
    unit_id: Mapped[uuid.UUID] = mapped_column()
    est_unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))

    product: Mapped[Product] = relationship(
        primaryjoin="RequisitionItem.product_id == Product.id", foreign_keys=[product_id]
    )
    unit: Mapped[Unit] = relationship(
        primaryjoin="RequisitionItem.unit_id == Unit.id", foreign_keys=[unit_id]
    )
