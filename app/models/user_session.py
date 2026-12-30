import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey
from app.models.user import User


class UserSession(UUIDPrimaryKey, Timestamps, db.Model):
    """One signed-in device. Revoking it ends access at once."""

    __tablename__ = "user_sessions"
    __table_args__ = (CheckConstraint("client IN ('web', 'mobile')", name="client"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    client: Mapped[str] = mapped_column(String(10))
    # Goes up each time the refresh token is exchanged. Old numbers mean reuse.
    generation: Mapped[int] = mapped_column(default=1)
    # The newest number the device has shown it received.
    confirmed_generation: Mapped[int] = mapped_column(server_default="0", default=0)
    refreshed_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    revoked_reason: Mapped[str | None] = mapped_column(String(50))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(300))

    user: Mapped[User] = relationship()
