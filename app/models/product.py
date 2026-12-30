"""What a company buys. Categories and units are the company's own lists."""
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, Text,
    UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned


class ProductCategory(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "product_categories"
    __table_args__ = (
        UniqueConstraint("company_id", "name"),
        UniqueConstraint("company_id", "id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)


class Unit(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    """How a product is counted, e.g. code BAG, name Bags."""

    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        UniqueConstraint("company_id", "id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)


class Product(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "category_id"],
            ["product_categories.company_id", "product_categories.id"],
        ),
        ForeignKeyConstraint(["company_id", "unit_id"], ["units.company_id", "units.id"]),
        CheckConstraint("gst_rate BETWEEN 0 AND 100", name="gst_rate"),
        Index(None, "category_id"),
        Index(None, "unit_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[uuid.UUID] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column()
    description: Mapped[str | None] = mapped_column(Text)
    specifications: Mapped[str | None] = mapped_column(Text)
    hsn_code: Mapped[str | None] = mapped_column(String(8))
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)

    category: Mapped[ProductCategory] = relationship(
        primaryjoin="Product.category_id == ProductCategory.id", foreign_keys=[category_id]
    )
    unit: Mapped[Unit] = relationship(
        primaryjoin="Product.unit_id == Unit.id", foreign_keys=[unit_id]
    )
