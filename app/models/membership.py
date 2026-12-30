"""Who belongs to which company and project."""
import uuid

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String,
    UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned
from app.models.company import Company
from app.models.user import User


class CompanyMembership(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "company_memberships"
    __table_args__ = (
        UniqueConstraint("company_id", "user_id"),
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "department_id"], ["departments.company_id", "departments.id"],
            use_alter=True,
        ),
        ForeignKeyConstraint(
            ["company_id", "reports_to_id"],
            ["company_memberships.company_id", "company_memberships.id"],
        ),
        CheckConstraint("reports_to_id <> id", name="not_own_manager"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    reports_to_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    job_title: Mapped[str | None] = mapped_column(String(100))
    is_company_admin: Mapped[bool] = mapped_column(server_default=text("false"), default=False)
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)

    user: Mapped[User] = relationship()
    company: Mapped[Company] = relationship()
    department: Mapped["Department | None"] = relationship(  # noqa: F821
        primaryjoin="CompanyMembership.department_id == Department.id",
        foreign_keys=[department_id],
    )
    reports_to: Mapped["CompanyMembership | None"] = relationship(
        primaryjoin="CompanyMembership.reports_to_id == remote(CompanyMembership.id)",
        foreign_keys=[reports_to_id],
    )


class ProjectMembership(UUIDPrimaryKey, Timestamps, db.Model):
    __tablename__ = "project_memberships"
    __table_args__ = (
        UniqueConstraint("project_id", "membership_id"),
        ForeignKeyConstraint(
            ["company_id", "project_id"], ["projects.company_id", "projects.id"]
        ),
        ForeignKeyConstraint(
            ["company_id", "membership_id"],
            ["company_memberships.company_id", "company_memberships.id"],
        ),
        Index(None, "membership_id"),
    )

    # The composite keys make it impossible to join a project of another company.
    company_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID] = mapped_column()

    membership: Mapped[CompanyMembership] = relationship(
        primaryjoin="ProjectMembership.membership_id == CompanyMembership.id",
        foreign_keys=[membership_id],
    )
