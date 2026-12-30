"""Who must approve what. Set up by Company Admins, never by code."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Numeric, String,
    UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned
from app.models.membership import CompanyMembership
from app.models.role import Role


class ApprovalWorkflow(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    """One version of a workflow. Versions of the same workflow share family_id."""

    __tablename__ = "approval_workflows"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("family_id", "version"),
        ForeignKeyConstraint(
            ["company_id", "project_id"], ["projects.company_id", "projects.id"]
        ),
        ForeignKeyConstraint(
            ["company_id", "department_id"], ["departments.company_id", "departments.id"]
        ),
        CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'INACTIVE')", name="status"),
        CheckConstraint("minor_change_policy IN ('RESTART', 'CARRY_FORWARD')",
                        name="minor_change_policy"),
        CheckConstraint("effective_to >= effective_from", name="dates"),
        Index(None, "company_id", "doc_type", "status"),
        Index(None, "project_id"),
        Index(None, "department_id"),
        # Only one unfinished edit at a time.
        Index("uq_approval_workflows_draft", "family_id", unique=True,
              postgresql_where=text("status = 'DRAFT'")),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    family_id: Mapped[uuid.UUID]
    version: Mapped[int]
    name: Mapped[str] = mapped_column(String(150))
    doc_type: Mapped[str] = mapped_column(String(40))
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    department_id: Mapped[uuid.UUID | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(20))
    effective_from: Mapped[date | None]
    effective_to: Mapped[date | None]
    minor_change_policy: Mapped[str] = mapped_column(String(20))
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    activated_at: Mapped[datetime | None]

    rules: Mapped[list["ApprovalWorkflowRule"]] = relationship(
        order_by="ApprovalWorkflowRule.min_amount", cascade="all, delete-orphan",
        primaryjoin="ApprovalWorkflow.id == foreign(ApprovalWorkflowRule.workflow_id)",
    )


class ApprovalWorkflowRule(UUIDPrimaryKey, db.Model):
    """An amount band: min < amount <= max. No max means no upper limit."""

    __tablename__ = "approval_workflow_rules"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        ForeignKeyConstraint(
            ["company_id", "workflow_id"],
            ["approval_workflows.company_id", "approval_workflows.id"],
        ),
        CheckConstraint("min_amount >= 0", name="min_amount"),
        CheckConstraint("max_amount > min_amount", name="band"),
        Index(None, "workflow_id"),
    )

    company_id: Mapped[uuid.UUID]
    workflow_id: Mapped[uuid.UUID] = mapped_column()
    min_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    max_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))

    levels: Mapped[list["ApprovalLevel"]] = relationship(
        order_by="ApprovalLevel.level_no", cascade="all, delete-orphan",
        primaryjoin="ApprovalWorkflowRule.id == foreign(ApprovalLevel.rule_id)",
    )


class ApprovalLevel(UUIDPrimaryKey, db.Model):
    """One step. Levels run one after the other."""

    __tablename__ = "approval_levels"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("rule_id", "level_no"),
        ForeignKeyConstraint(
            ["company_id", "rule_id"],
            ["approval_workflow_rules.company_id", "approval_workflow_rules.id"],
        ),
        CheckConstraint("completion IN ('ALL', 'ANY', 'MIN_N')", name="completion"),
        CheckConstraint("(completion = 'MIN_N') = (min_approvals IS NOT NULL)",
                        name="min_approvals_when_needed"),
        CheckConstraint("min_approvals > 0", name="min_approvals"),
        CheckConstraint("sla_hours > 0", name="sla_hours"),
    )

    company_id: Mapped[uuid.UUID]
    rule_id: Mapped[uuid.UUID] = mapped_column()
    level_no: Mapped[int]
    name: Mapped[str | None] = mapped_column(String(100))
    completion: Mapped[str] = mapped_column(String(10))
    min_approvals: Mapped[int | None]
    remarks_required: Mapped[bool]
    allow_delegation: Mapped[bool]
    sla_hours: Mapped[int | None]

    approvers: Mapped[list["ApprovalLevelAssignee"]] = relationship(
        order_by="ApprovalLevelAssignee.slot_no", cascade="all, delete-orphan",
        primaryjoin="ApprovalLevel.id == foreign(ApprovalLevelAssignee.level_id)",
    )


class ApprovalLevelAssignee(UUIDPrimaryKey, db.Model):
    """A slot: how to find the people for it. Slots of one level run side by side."""

    __tablename__ = "approval_level_assignees"
    __table_args__ = (
        UniqueConstraint("level_id", "slot_no"),
        ForeignKeyConstraint(
            ["company_id", "level_id"], ["approval_levels.company_id", "approval_levels.id"]
        ),
        ForeignKeyConstraint(["company_id", "role_id"], ["roles.company_id", "roles.id"]),
        ForeignKeyConstraint(
            ["company_id", "membership_id"],
            ["company_memberships.company_id", "company_memberships.id"],
        ),
        CheckConstraint(
            "resolver_type IN ('ROLE_IN_PROJECT', 'ROLE_IN_COMPANY', 'USER',"
            " 'DEPARTMENT_HEAD', 'REPORTING_MANAGER')", name="resolver_type"),
        CheckConstraint("(resolver_type IN ('ROLE_IN_PROJECT', 'ROLE_IN_COMPANY'))"
                        " = (role_id IS NOT NULL)", name="role"),
        CheckConstraint("(resolver_type = 'USER') = (membership_id IS NOT NULL)", name="member"),
        CheckConstraint("holder_rule IN ('ANY', 'EVERY')", name="holder_rule"),
        Index(None, "role_id"),
        Index(None, "membership_id"),
    )

    company_id: Mapped[uuid.UUID]
    level_id: Mapped[uuid.UUID] = mapped_column()
    slot_no: Mapped[int]
    resolver_type: Mapped[str] = mapped_column(String(30))
    role_id: Mapped[uuid.UUID | None] = mapped_column()
    membership_id: Mapped[uuid.UUID | None] = mapped_column()
    # Several people can have the role: is one of them enough, or must all approve?
    holder_rule: Mapped[str] = mapped_column(String(10))

    role: Mapped[Role | None] = relationship(
        primaryjoin="ApprovalLevelAssignee.role_id == Role.id", foreign_keys=[role_id]
    )
    member: Mapped[CompanyMembership | None] = relationship(
        primaryjoin="ApprovalLevelAssignee.membership_id == CompanyMembership.id",
        foreign_keys=[membership_id],
    )
