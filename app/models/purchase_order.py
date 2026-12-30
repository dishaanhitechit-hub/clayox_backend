import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, ForeignKeyConstraint, Index, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import UUIDPrimaryKey
from app.models.document import Document
from app.models.product import Product, Unit
from app.models.requisition import RequisitionItem
from app.models.supplier import Supplier


class PurchaseOrder(db.Model):
    """An order to a supplier. Its number, status, project and total are in documents."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(["company_id", "id"], ["documents.company_id", "documents.id"]),
        ForeignKeyConstraint(
            ["company_id", "supplier_id"], ["suppliers.company_id", "suppliers.id"]
        ),
        Index(None, "supplier_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # the document's ID
    company_id: Mapped[uuid.UUID]
    order_date: Mapped[date]
    supplier_id: Mapped[uuid.UUID] = mapped_column()
    # GST state codes. The same state gives CGST + SGST, another one IGST.
    supplier_state: Mapped[str] = mapped_column(String(2))
    place_of_supply: Mapped[str] = mapped_column(String(2))
    payment_terms: Mapped[str | None] = mapped_column(String(500))
    delivery_terms: Mapped[str | None] = mapped_column(String(500))
    delivery_address: Mapped[str | None] = mapped_column(String(500))
    expected_delivery: Mapped[date | None]
    remarks: Mapped[str | None] = mapped_column(Text)
    # The revision the supplier has. A change being prepared does not alter it.
    issued_revision_no: Mapped[int | None]
    issued_at: Mapped[datetime | None]

    document: Mapped[Document] = relationship(
        primaryjoin="PurchaseOrder.id == Document.id", foreign_keys=[id], viewonly=True
    )
    supplier: Mapped[Supplier] = relationship(
        primaryjoin="PurchaseOrder.supplier_id == Supplier.id", foreign_keys=[supplier_id]
    )
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        order_by="PurchaseOrderItem.line_no", cascade="all, delete-orphan",
        primaryjoin="PurchaseOrder.id == foreign(PurchaseOrderItem.purchase_order_id)",
    )


class PurchaseOrderItem(UUIDPrimaryKey, db.Model):
    """One line, always from one line of an approved requisition."""

    __tablename__ = "purchase_order_items"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "purchase_order_id"],
            ["purchase_orders.company_id", "purchase_orders.id"],
        ),
        ForeignKeyConstraint(
            ["company_id", "product_id"], ["products.company_id", "products.id"]
        ),
        ForeignKeyConstraint(["company_id", "unit_id"], ["units.company_id", "units.id"]),
        CheckConstraint("quantity > 0 OR (quantity = 0 AND issued_quantity IS NOT NULL)",
                        name="quantity"),
        CheckConstraint("unit_price >= 0", name="unit_price"),
        CheckConstraint("discount >= 0 AND taxable >= 0", name="discount"),
        Index(None, "purchase_order_id"),
        Index(None, "product_id"),
    )

    company_id: Mapped[uuid.UUID]
    purchase_order_id: Mapped[uuid.UUID] = mapped_column()
    line_no: Mapped[int]
    product_id: Mapped[uuid.UUID] = mapped_column()
    description: Mapped[str | None] = mapped_column(String(500))
    specification: Mapped[str | None] = mapped_column(Text)
    unit_id: Mapped[uuid.UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3))
    # What the supplier was last told. Empty until the first issue.
    issued_quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    taxable: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    cgst: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    sgst: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    igst: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))

    product: Mapped[Product] = relationship(
        primaryjoin="PurchaseOrderItem.product_id == Product.id", foreign_keys=[product_id]
    )
    unit: Mapped[Unit] = relationship(
        primaryjoin="PurchaseOrderItem.unit_id == Unit.id", foreign_keys=[unit_id]
    )
    allocation: Mapped["RequisitionAllocation"] = relationship(
        cascade="all, delete-orphan", uselist=False, back_populates="po_item",
        primaryjoin="PurchaseOrderItem.id == foreign(RequisitionAllocation.po_item_id)",
    )


class RequisitionAllocation(UUIDPrimaryKey, db.Model):
    """How much of a requisition line this order line holds. Active ones count
    against the approved quantity, starting with the order's first draft."""

    __tablename__ = "requisition_allocations"
    __table_args__ = (
        UniqueConstraint("po_item_id"),
        ForeignKeyConstraint(
            ["company_id", "requisition_item_id"],
            ["requisition_items.company_id", "requisition_items.id"],
        ),
        ForeignKeyConstraint(
            ["company_id", "po_item_id"],
            ["purchase_order_items.company_id", "purchase_order_items.id"],
        ),
        CheckConstraint("status IN ('ACTIVE', 'RELEASED')", name="status"),
        CheckConstraint("quantity >= 0", name="quantity"),
        Index(None, "requisition_item_id", "status"),
    )

    company_id: Mapped[uuid.UUID]
    requisition_item_id: Mapped[uuid.UUID] = mapped_column()
    po_item_id: Mapped[uuid.UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3))
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")

    requisition_item: Mapped[RequisitionItem] = relationship(
        primaryjoin="RequisitionAllocation.requisition_item_id == RequisitionItem.id",
        foreign_keys=[requisition_item_id],
    )
    po_item: Mapped[PurchaseOrderItem] = relationship(
        primaryjoin="RequisitionAllocation.po_item_id == PurchaseOrderItem.id",
        foreign_keys=[po_item_id], back_populates="allocation",
    )
