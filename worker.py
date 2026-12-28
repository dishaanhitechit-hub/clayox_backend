"""Outbox worker. Run it next to the API: python worker.py"""
import logging
import signal
import threading

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402
from app.core.event_engine.worker import run  # noqa: E402

if __name__ == "__main__":
    app = create_app()
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    logging.getLogger("app.worker").info("worker started")
    run(app, stop)
    logging.getLogger("app.worker").info("worker stopped")
