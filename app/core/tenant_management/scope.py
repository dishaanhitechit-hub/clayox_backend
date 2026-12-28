"""Tells PostgreSQL which companies the current request may touch.

Row-level security then hides every other company's rows, even if a query
forgets its company filter. A request starts with no companies at all.
Code outside a request (worker, commands) may see everything.
"""
from contextlib import contextmanager

from flask import g, has_request_context
from sqlalchemy import event, text

from app.extensions import db

EVERYTHING = "*"
_SET = text(
    "SELECT set_config('app.company_ids', :companies, true),"
    " set_config('app.user_id', :user_id, true)"
)


def _current() -> dict:
    if not has_request_context():
        return {"companies": EVERYTHING, "user_id": ""}
    return g.get("scope") or {"companies": "", "user_id": ""}


def _apply() -> None:
    # The settings last for one transaction, so pooled connections never leak them.
    if db.session().in_transaction():
        db.session.execute(_SET, _current())


def set_scope(companies, user_id) -> None:
    """companies: a list of company IDs, or EVERYTHING."""
    if companies != EVERYTHING:
        companies = ",".join(str(company_id) for company_id in companies)
    g.scope = {"companies": companies, "user_id": str(user_id)}
    _apply()


@contextmanager
def everything():
    """For the few questions that are really about all companies."""
    before = _current()
    if has_request_context():
        g.scope = {**before, "companies": EVERYTHING}
        _apply()
    try:
        yield
    finally:
        if has_request_context():
            g.scope = before
            _apply()


def enforce_scope() -> None:
    if not event.contains(db.session, "after_begin", _on_begin):
        event.listen(db.session, "after_begin", _on_begin)


def _on_begin(session, transaction, connection) -> None:
    connection.execute(_SET, _current())
