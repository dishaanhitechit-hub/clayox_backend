import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import UUIDPrimaryKey


class OutboxEvent(UUIDPrimaryKey, db.Model):
    """Work to do after a business transaction commits, such as notifications."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'DONE', 'FAILED')", name="status"),
        Index(
            "ix_outbox_events_pending", "available_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    event_type: Mapped[str] = mapped_column(String(100))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))
    payload: Mapped[dict] = mapped_column(JSONB)
    correlation_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(20), server_default="PENDING")
    attempts: Mapped[int] = mapped_column(server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    available_at: Mapped[datetime] = mapped_column(server_default=func.now())
    processed_at: Mapped[datetime | None]
