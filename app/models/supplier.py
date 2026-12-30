import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned


class Supplier(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        UniqueConstraint("company_id", "gstin"),
        UniqueConstraint("company_id", "id"),
        CheckConstraint(
            "(bank_account_encrypted IS NULL) = (bank_account_last4 IS NULL)", name="bank"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    pan: Mapped[str | None] = mapped_column(String(10))
    # GST state code. It decides between CGST + SGST and IGST on purchase orders.
    state_code: Mapped[str | None] = mapped_column(String(2))
    address: Mapped[str | None] = mapped_column(Text)
    contact_person: Mapped[str | None] = mapped_column(String(150))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    payment_terms: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)

    # Read and changed only through /bank-details, which has its own permission.
    bank_account_holder: Mapped[str | None] = mapped_column(String(150))
    bank_name: Mapped[str | None] = mapped_column(String(150))
    bank_branch: Mapped[str | None] = mapped_column(String(150))
    bank_ifsc: Mapped[str | None] = mapped_column(String(11))
    bank_account_encrypted: Mapped[str | None] = mapped_column(Text)
    bank_account_last4: Mapped[str | None] = mapped_column(String(4))
