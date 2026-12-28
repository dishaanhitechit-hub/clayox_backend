"""Who changed users, roles, workflows or settings. Append-only."""
from flask import g, has_request_context, request

from app.extensions import db
from app.models.audit_log import AuditLog
from app.utils.masking import mask


def snapshot(row, names) -> dict:
    """Column values in a form that can be stored as JSON."""
    values = {name: getattr(row, name) for name in names}
    return {
        name: value if value is None or isinstance(value, (str, int, bool)) else str(value)
        for name, value in values.items()
    }


def record(action, entity_type, entity_id=None, *, company_id=None, actor_id=None,
           before=None, after=None) -> AuditLog:
    """Add an audit row to the current transaction. The caller commits.

    The actor is the signed-in user unless another one is given.
    """
    entry = AuditLog(
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        company_id=company_id,
        actor_id=actor_id or getattr(g.get("user"), "id", None),
        before=mask(before),
        after=mask(after),
        correlation_id=g.get("correlation_id"),
    )
    if has_request_context():
        entry.ip_address = request.remote_addr
        entry.user_agent = (request.user_agent.string or "")[:300] or None
    db.session.add(entry)
    return entry
