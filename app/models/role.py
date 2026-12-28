import uuid

from sqlalchemy import (
    Column, ForeignKey, ForeignKeyConstraint, Index, String, Table, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned
from app.models.permission import Permission

role_permissions = Table(
    "role_permissions", db.metadata,
    Column("role_id", ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", ForeignKey("permissions.id"), primary_key=True, index=True),
)


class Role(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    """A named set of permissions, defined by each company."""

    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("company_id", "name"),
        UniqueConstraint("company_id", "id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))

    permissions: Mapped[list[Permission]] = relationship(
        secondary=role_permissions, order_by=(Permission.module, Permission.action)
    )


class RoleAssignment(UUIDPrimaryKey, Timestamps, db.Model):
    """A person's role: in one project, or in the whole company if project is null."""

    __tablename__ = "role_assignments"
    __table_args__ = (
        UniqueConstraint("membership_id", "role_id", "project_id",
                         postgresql_nulls_not_distinct=True),
        ForeignKeyConstraint(
            ["company_id", "membership_id"],
            ["company_memberships.company_id", "company_memberships.id"],
        ),
        ForeignKeyConstraint(["company_id", "role_id"], ["roles.company_id", "roles.id"]),
        # A project role needs a place in that project.
        ForeignKeyConstraint(
            ["project_id", "membership_id"],
            ["project_memberships.project_id", "project_memberships.membership_id"],
        ),
        Index(None, "role_id"),
        Index(None, "project_id"),
    )

    company_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID]
    role_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID | None]

    role: Mapped[Role] = relationship(
        primaryjoin="RoleAssignment.role_id == Role.id", foreign_keys=[role_id]
    )
