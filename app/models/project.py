import uuid
from datetime import date

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.base import Timestamps, UUIDPrimaryKey, Versioned


class Project(UUIDPrimaryKey, Timestamps, Versioned, db.Model):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        # Target for composite foreign keys, which keep companies apart.
        UniqueConstraint("company_id", "id"),
        CheckConstraint("end_date >= start_date", name="dates"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(300))
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)
