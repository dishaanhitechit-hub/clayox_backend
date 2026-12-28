import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Numeric, String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned
from app.models.project import Project
from app.models.user import User


class Document(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    """What every business document has in common. Its own data, such as items,
    lives in the module's tables, whose primary key is this same ID."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("company_id", "doc_type", "doc_number"),
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "project_id"], ["projects.company_id", "projects.id"]
        ),
        ForeignKeyConstraint(
            ["company_id", "department_id"], ["departments.company_id", "departments.id"]
        ),
        CheckConstraint("amount >= 0", name="amount"),
        Index(None, "company_id", "doc_type", "status"),
        Index(None, "project_id"),
        Index(None, "department_id"),
    )

    company_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID] = mapped_column()
    department_id: Mapped[uuid.UUID | None]
    doc_type: Mapped[str] = mapped_column(String(40))
    doc_number: Mapped[str] = mapped_column(String(100))
    module: Mapped[str] = mapped_column(String(50))
    title: Mapped[str | None] = mapped_column(String(300))
    # Changed only by document_engine.service.transition().
    status: Mapped[str] = mapped_column(String(30))
    current_revision: Mapped[int]
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    created_by: Mapped[User] = relationship()
    project: Mapped[Project] = relationship(
        primaryjoin="Document.project_id == Project.id", foreign_keys=[project_id]
    )
