"""Small helpers for reading and changing rows."""
from sqlalchemy import func, select

from app.common.errors import Conflict
from app.extensions import db


def paginate(statement, query: dict) -> dict:
    """Run one page of a SELECT in the database."""
    total = db.session.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    page, size = query["page"], query["page_size"]
    rows = db.session.scalars(statement.limit(size).offset((page - 1) * size)).all()
    return {"data": rows, "meta": {"page": page, "page_size": size, "total": total}}


def check_version(row, given: int) -> None:
    """The user must have edited the latest version of the row."""
    if row.row_version != given:
        raise Conflict


def assign(row, data: dict, names) -> None:
    for name in names:
        setattr(row, name, data[name])
