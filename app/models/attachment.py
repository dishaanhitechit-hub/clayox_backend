import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, ForeignKeyConstraint, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import UUIDPrimaryKey
from app.models.user import User


class Attachment(UUIDPrimaryKey, db.Model):
    """A file on a document. Removing hides it; the file stays for the history."""

    __tablename__ = "attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "document_id"], ["documents.company_id", "documents.id"]
        ),
    )

    company_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID] = mapped_column(index=True)
    revision_no: Mapped[int]
    file_name: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    removed_at: Mapped[datetime | None]
    removed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    uploaded_by: Mapped[User] = relationship(foreign_keys=[uploaded_by_id])
