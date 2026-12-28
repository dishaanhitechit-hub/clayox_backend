import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, ForeignKeyConstraint, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import UUIDPrimaryKey
from app.models.user import User


class DocumentRevision(UUIDPrimaryKey, db.Model):
    """The full content of a document after a save. Append-only."""

    __tablename__ = "document_revisions"
    __table_args__ = (
        UniqueConstraint("document_id", "revision_no"),
        ForeignKeyConstraint(
            ["company_id", "document_id"], ["documents.company_id", "documents.id"]
        ),
    )

    company_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    revision_no: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSONB)
    changes: Mapped[list] = mapped_column(JSONB)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    created_by: Mapped[User] = relationship()
