import logging

from flask import current_app

log = logging.getLogger(__name__)


class EmailNotConfigured(RuntimeError):
    pass


def send_email(to: str, subject: str, body: str) -> None:
    """Development writes emails to the worker's log. Real delivery is Phase 11."""
    if current_app.config["APP_ENV"] != "development":
        raise EmailNotConfigured("Email delivery is not set up yet")
    log.info("development email", extra={"to": to, "subject": subject, "body": body})
