import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger, ForeignKey, ForeignKeyConstraint, Identity, Index, String, Text, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import User


class ApprovalHistory(db.Model):
    """Everything that happened in an approval. Append-only."""

    __tablename__ = "approval_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "instance_id"],
            ["approval_instances.company_id", "approval_instances.id"],
        ),
        ForeignKeyConstraint(
            ["company_id", "task_id"], ["approval_tasks.company_id", "approval_tasks.id"]
        ),
        Index(None, "instance_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    company_id: Mapped[uuid.UUID]
    instance_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    cycle_no: Mapped[int]
    revision_no: Mapped[int]
    level_no: Mapped[int | None]
    task_id: Mapped[uuid.UUID | None]
    action: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    on_behalf_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    remarks: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB)
    correlation_id: Mapped[uuid.UUID | None]
    acted_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())

    actor: Mapped[User] = relationship(foreign_keys=[actor_id])
    on_behalf_of: Mapped[User | None] = relationship(foreign_keys=[on_behalf_of_id])
