"""One approval of one document, from submission to its end."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY, CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric,
    String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import UUIDPrimaryKey
from app.models.document import Document
from app.models.user import User


class ApprovalInstance(UUIDPrimaryKey, db.Model):
    """A new row for every submission of the document (a "cycle")."""

    __tablename__ = "approval_instances"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("document_id", "cycle_no"),
        ForeignKeyConstraint(
            ["company_id", "document_id"], ["documents.company_id", "documents.id"]
        ),
        ForeignKeyConstraint(
            ["company_id", "workflow_id"],
            ["approval_workflows.company_id", "approval_workflows.id"],
        ),
        CheckConstraint(
            "status IN ('PENDING', 'CONFIG_ERROR', 'APPROVED', 'REJECTED', 'RETURNED',"
            " 'CANCELLED')", name="status"),
        Index("uq_approval_instances_open", "document_id", unique=True,
              postgresql_where=text("status IN ('PENDING', 'CONFIG_ERROR')")),
        Index(None, "company_id", "status"),
        Index(None, "workflow_id"),
    )

    company_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID] = mapped_column()
    cycle_no: Mapped[int]
    revision_no: Mapped[int]
    # What the workflow was chosen by.
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    department_id: Mapped[uuid.UUID | None]
    requester_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # Empty when no workflow was found.
    workflow_id: Mapped[uuid.UUID | None] = mapped_column()
    # The part of the workflow in use, so later edits do not change this approval.
    workflow_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(String(20))
    current_level: Mapped[int | None]
    # Why nobody can approve: [{"level_no": 2, "reason": "..."}]
    problems: Mapped[list] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]

    document: Mapped[Document] = relationship(
        primaryjoin="ApprovalInstance.document_id == Document.id", foreign_keys=[document_id]
    )
    requester: Mapped[User] = relationship()
    levels: Mapped[list["ApprovalInstanceLevel"]] = relationship(
        order_by="ApprovalInstanceLevel.level_no",
        primaryjoin="ApprovalInstance.id == foreign(ApprovalInstanceLevel.instance_id)",
    )


class ApprovalInstanceLevel(UUIDPrimaryKey, db.Model):
    __tablename__ = "approval_instance_levels"
    __table_args__ = (
        UniqueConstraint("instance_id", "level_no"),
        ForeignKeyConstraint(
            ["company_id", "instance_id"],
            ["approval_instances.company_id", "approval_instances.id"],
        ),
        CheckConstraint("status IN ('WAITING', 'ACTIVE', 'COMPLETED', 'CARRIED_FORWARD',"
                        " 'STOPPED')", name="status"),
    )

    company_id: Mapped[uuid.UUID]
    instance_id: Mapped[uuid.UUID] = mapped_column()
    level_no: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    # How many separate approvals the level was started with.
    unit_count: Mapped[int | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class ApprovalTask(UUIDPrimaryKey, db.Model):
    """One person's decision to make."""

    __tablename__ = "approval_tasks"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "instance_id"],
            ["approval_instances.company_id", "approval_instances.id"],
        ),
        CheckConstraint(
            "status IN ('PENDING', 'WAITING_REPLY', 'APPROVED', 'REJECTED', 'RETURNED',"
            " 'DELEGATED', 'REASSIGNED', 'CLOSED')", name="status"),
        Index(None, "assignee_id", "status"),
        Index(None, "instance_id", "level_no"),
        Index("uq_approval_tasks_open", "instance_id", "assignee_id", unique=True,
              postgresql_where=text("status IN ('PENDING', 'WAITING_REPLY')")),
    )

    company_id: Mapped[uuid.UUID]
    instance_id: Mapped[uuid.UUID] = mapped_column()
    level_no: Mapped[int]
    # The approvals this person can give. People who share one number are
    # alternatives: the first to approve fills it.
    units: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    assignee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    on_behalf_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20))
    remarks: Mapped[str | None] = mapped_column(Text)
    # The latest question and answer. All of them are in approval_history.
    question: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    assigned_at: Mapped[datetime] = mapped_column(server_default=func.now())
    due_at: Mapped[datetime | None]
    acted_at: Mapped[datetime | None]

    instance: Mapped[ApprovalInstance] = relationship(
        primaryjoin="ApprovalTask.instance_id == ApprovalInstance.id",
        foreign_keys=[instance_id],
    )
    assignee: Mapped[User] = relationship(foreign_keys=[assignee_id])
    on_behalf_of: Mapped[User | None] = relationship(foreign_keys=[on_behalf_of_id])
