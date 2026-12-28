from sqlalchemy import CheckConstraint, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned


class Company(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint("financial_year_start_month BETWEEN 1 AND 12", name="fy_month"),
    )

    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    pan: Mapped[str | None] = mapped_column(String(10))
    address: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)
    # Settings the Company Admin controls
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    timezone: Mapped[str] = mapped_column(String(50), server_default="Asia/Kolkata")
    financial_year_start_month: Mapped[int] = mapped_column(server_default="4")
    document_number_format: Mapped[str] = mapped_column(
        String(60), server_default="{TYPE}/{PROJECT}/{FY}/{SEQ}"
    )
