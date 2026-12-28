import uuid

from sqlalchemy import ForeignKeyConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class NumberSequence(db.Model):
    """Last number given, per project, document type and financial year."""

    __tablename__ = "number_sequences"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "project_id"], ["projects.company_id", "projects.id"]
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    prefix: Mapped[str] = mapped_column(String(20), primary_key=True)
    financial_year: Mapped[str] = mapped_column(String(10), primary_key=True)
    last_value: Mapped[int]
