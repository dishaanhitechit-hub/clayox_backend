import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey
from app.models.user import User


class ApprovalDelegation(UUIDPrimaryKey, Timestamps, db.Model):
    """While someone is away, their new approvals go to a colleague."""

    __tablename__ = "approval_delegations"
    __table_args__ = (
        # Both people must belong to this company.
        ForeignKeyConstraint(
            ["company_id", "delegator_id"],
            ["company_memberships.company_id", "company_memberships.user_id"],
        ),
        ForeignKeyConstraint(
            ["company_id", "delegate_id"],
            ["company_memberships.company_id", "company_memberships.user_id"],
        ),
        ForeignKeyConstraint(
            ["company_id", "project_id"], ["projects.company_id", "projects.id"]
        ),
        CheckConstraint("delegate_id <> delegator_id", name="not_self"),
        CheckConstraint("ends_on >= starts_on", name="dates"),
        Index(None, "company_id", "delegator_id"),
        Index(None, "company_id", "delegate_id"),
        Index(None, "project_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    delegator_id: Mapped[uuid.UUID] = mapped_column()
    delegate_id: Mapped[uuid.UUID] = mapped_column()
    # Empty means every document type, or every project.
    doc_type: Mapped[str | None] = mapped_column(String(40))
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    reason: Mapped[str | None] = mapped_column(String(500))
    ended_at: Mapped[datetime | None]
    ended_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    delegator: Mapped[User] = relationship(
        primaryjoin="ApprovalDelegation.delegator_id == User.id", foreign_keys=[delegator_id]
    )
    delegate: Mapped[User] = relationship(
        primaryjoin="ApprovalDelegation.delegate_id == User.id", foreign_keys=[delegate_id]
    )
