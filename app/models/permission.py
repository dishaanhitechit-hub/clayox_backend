from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import UUIDPrimaryKey


class Permission(UUIDPrimaryKey, db.Model):
    """One action in one module. Rows are added by migrations, never by users."""

    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("module", "action"),)

    module: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(20))

    @property
    def key(self) -> str:
        return f"{self.module}.{self.action}"
