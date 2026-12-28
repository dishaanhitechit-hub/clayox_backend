"""Reliable events: written with the business data, handled after commit."""
from collections import defaultdict
from collections.abc import Callable

from flask import g

from app.extensions import db
from app.models.outbox_event import OutboxEvent

_handlers: dict[str, list[Callable]] = defaultdict(list)


def publish(event_type: str, payload: dict, *, company_id=None) -> OutboxEvent:
    """Add an event to the current transaction. The caller commits."""
    event = OutboxEvent(
        event_type=event_type,
        payload=payload,
        company_id=company_id,
        correlation_id=g.get("correlation_id"),
    )
    db.session.add(event)
    return event


def subscribe(event_type: str):
    """Register a handler. It may run more than once, so it must be repeatable."""
    def decorator(handler):
        _handlers[event_type].append(handler)
        return handler
    return decorator


def handlers_for(event_type: str) -> tuple[Callable, ...]:
    return tuple(_handlers.get(event_type, ()))
