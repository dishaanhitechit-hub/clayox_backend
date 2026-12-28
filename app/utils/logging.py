"""One JSON object per log line, each with the request's correlation ID."""
import json
import logging
import sys
from datetime import datetime, timezone

from flask import g, has_app_context

STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if has_app_context() and "correlation_id" in g:
            entry["correlation_id"] = str(g.correlation_id)
        entry |= {k: v for k, v in vars(record).items() if k not in STANDARD}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.set_name("clayox")
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if h.get_name() != "clayox"] + [handler]
    root.setLevel(level)
    # Our own request log replaces werkzeug's, which would print query strings.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
