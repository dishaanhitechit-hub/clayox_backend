"""Takes events from the outbox and runs their handlers.

One transaction per event. SKIP LOCKED lets several workers run together.
"""
import logging
import threading
from datetime import timedelta

from flask import g
from sqlalchemy import func, select

from app.core.event_engine import handlers_for
from app.extensions import db
from app.models.outbox_event import OutboxEvent

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 8
MAX_DELAY_SECONDS = 3600


def retry_delay(attempts: int) -> timedelta:
    """10s, 20s, 40s ... up to one hour."""
    return timedelta(seconds=min(10 * 2 ** (attempts - 1), MAX_DELAY_SECONDS))


def process_next() -> bool:
    """Handle one due event. Returns False when nothing is waiting."""
    event = db.session.scalar(
        select(OutboxEvent)
        .where(OutboxEvent.status == "PENDING", OutboxEvent.available_at <= func.now())
        .order_by(OutboxEvent.available_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if event is None:
        db.session.rollback()
        return False

    event_id, event_type = event.id, event.event_type
    g.correlation_id = event.correlation_id or event_id
    event.attempts += 1
    try:
        # The savepoint undoes a failed handler's changes but keeps our lock.
        with db.session.begin_nested():
            for handler in handlers_for(event_type):
                handler(event)
        event.status = "DONE"
        event.processed_at = func.clock_timestamp()
        event.last_error = None
    except Exception as error:
        failed = event.attempts >= MAX_ATTEMPTS
        event.status = "FAILED" if failed else "PENDING"
        event.available_at = func.clock_timestamp() + retry_delay(event.attempts)
        event.last_error = f"{type(error).__name__}: {error}"[:1000]
        log.exception("event handler failed", extra={
            "event_id": event_id, "event_type": event_type, "gave_up": failed,
        })
    db.session.commit()
    return True


def run(app, stop: threading.Event, idle_seconds: float = 2) -> None:
    while not stop.is_set():
        worked = False
        try:
            with app.app_context():
                worked = process_next()
        except Exception:
            # For example the database restarting. Keep the worker alive.
            log.exception("worker error")
        if not worked:
            stop.wait(idle_seconds)
