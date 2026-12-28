import uuid

from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned
from app.models.membership import CompanyMembership


class Department(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("company_id", "name"),
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "head_membership_id"],
            ["company_memberships.company_id", "company_memberships.id"],
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    name: Mapped[str] = mapped_column(String(150))
    head_membership_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)

    head: Mapped[CompanyMembership | None] = relationship(
        primaryjoin="Department.head_membership_id == CompanyMembership.id",
        foreign_keys=[head_membership_id],
    )
