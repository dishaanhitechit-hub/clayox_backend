import threading
import uuid

import pytest
from sqlalchemy import func, select

from app.core import event_engine
from app.core.event_engine import publish, subscribe
from app.core.event_engine.worker import MAX_ATTEMPTS, process_next, run
from app.extensions import db
from app.models.audit_log import AuditLog
from app.models.outbox_event import OutboxEvent


@pytest.fixture(autouse=True)
def no_handlers(ctx, monkeypatch):
    from collections import defaultdict
    monkeypatch.setattr(event_engine, "_handlers", defaultdict(list))


def _publish(name="sample"):
    event = publish(name, {"n": 1})
    db.session.commit()
    return event.id


def _count():
    return db.session.scalar(select(func.count()).select_from(OutboxEvent))


def test_rollback_also_removes_the_event():
    publish("sample", {})
    db.session.flush()
    db.session.rollback()
    assert _count() == 0


def test_event_is_handled_once():
    seen = []
    subscribe("sample")(lambda event: seen.append(event.payload))
    event_id = _publish()
    assert process_next() is True
    assert process_next() is False
    assert seen == [{"n": 1}]
    event = db.session.get(OutboxEvent, event_id)
    assert event.status == "DONE"
    assert event.processed_at


def test_failure_undoes_handler_changes_and_retries_later():
    entity = str(uuid.uuid4())

    @subscribe("sample")
    def broken(event):
        db.session.add(AuditLog(action="x", entity_type="x", entity_id=entity))
        db.session.flush()
        raise RuntimeError("no network")

    event_id = _publish()
    assert process_next() is True
    assert process_next() is False  # waiting for the retry time
    event = db.session.get(OutboxEvent, event_id)
    assert (event.status, event.attempts) == ("PENDING", 1)
    assert "no network" in event.last_error
    assert db.session.scalar(select(AuditLog).where(AuditLog.entity_id == entity)) is None


def test_database_error_in_handler_does_not_lose_the_event():
    from sqlalchemy import text
    subscribe("sample")(lambda event: db.session.execute(text("SELECT 1/0")))
    event_id = _publish()
    process_next()
    assert db.session.get(OutboxEvent, event_id).attempts == 1


def test_gives_up_after_the_last_attempt():
    def broken(event):
        raise RuntimeError("still down")
    subscribe("sample")(broken)
    event_id = _publish()
    db.session.get(OutboxEvent, event_id).attempts = MAX_ATTEMPTS - 1
    db.session.commit()
    process_next()
    assert db.session.get(OutboxEvent, event_id).status == "FAILED"


def test_two_workers_never_handle_the_same_event(ctx):
    seen, lock = [], threading.Lock()
    both_busy = threading.Barrier(2, timeout=10)

    @subscribe("sample")
    def handler(event):
        with lock:
            seen.append(event.id)
            first_two = len(seen) <= 2
        if first_two:
            both_busy.wait()  # proves two events are held at the same time

    expected = {_publish() for _ in range(20)}
    stop = threading.Event()
    workers = [threading.Thread(target=run, args=(ctx, stop, 0.05)) for _ in range(2)]
    for worker in workers:
        worker.start()
    for _ in range(200):
        with lock:
            if len(seen) >= 20:
                break
        stop.wait(0.05)
    stop.set()
    for worker in workers:
        worker.join(10)
    assert len(seen) == 20
    assert set(seen) == expected
