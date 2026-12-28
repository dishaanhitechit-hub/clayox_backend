"""Correlation ID, request log and safety headers for every request."""
import logging
import time
import uuid

from flask import Flask, g, request

log = logging.getLogger("app.request")


def _correlation_id() -> uuid.UUID:
    try:
        return uuid.UUID(request.headers.get("X-Correlation-Id", ""))
    except ValueError:
        return uuid.uuid4()


def register_request_context(app: Flask) -> None:
    @app.before_request
    def start():
        g.correlation_id = _correlation_id()
        g.started_at = time.perf_counter()

    @app.after_request
    def finish(response):
        response.headers["X-Correlation-Id"] = str(g.correlation_id)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("Cache-Control", "no-store")
        # The query string is left out: it can hold personal data.
        log.info("request", extra={
            "method": request.method,
            "path": request.path,
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - g.started_at) * 1000, 1),
        })
        return response
