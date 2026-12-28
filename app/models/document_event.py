import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger, ForeignKey, ForeignKeyConstraint, Identity, Index, String, Text, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import User


class DocumentEvent(db.Model):
    """One line of a document's history. Append-only."""

    __tablename__ = "document_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "document_id"], ["documents.company_id", "documents.id"]
        ),
        Index(None, "document_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    company_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    doc_type: Mapped[str] = mapped_column(String(40))
    revision_no: Mapped[int]
    event_type: Mapped[str] = mapped_column(String(50))
    # Empty when the system acted by itself.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    previous_status: Mapped[str | None] = mapped_column(String(30))
    new_status: Mapped[str | None] = mapped_column(String(30))
    remarks: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column("metadata", JSONB)
    correlation_id: Mapped[uuid.UUID | None]
    # The clock, not the transaction start, so times follow the real order.
    occurred_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())

    actor: Mapped[User | None] = relationship()
