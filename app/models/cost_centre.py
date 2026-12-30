import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, Text,
    UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned
from app.models.project import Project


class CostCentre(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    """A CC code: what spending is booked to. Without a project, every project can use it."""

    __tablename__ = "cost_centres"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "project_id"], ["projects.company_id", "projects.id"]
        ),
        CheckConstraint("budget >= 0", name="budget"),
        Index(None, "project_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    budget: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)

    project: Mapped[Project | None] = relationship(
        primaryjoin="CostCentre.project_id == Project.id", foreign_keys=[project_id]
    )
