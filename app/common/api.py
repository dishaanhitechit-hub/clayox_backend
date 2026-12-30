"""The API object: consistent errors for every endpoint, plus OpenAPI output."""
import logging
import math
import time

from flask import g, jsonify
from flask_smorest import Api
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from werkzeug.exceptions import HTTPException

from app.common.errors import AppError, Conflict
from app.common.schemas import ErrorResponse

log = logging.getLogger(__name__)

HTTP_CODES = {
    400: "BAD_REQUEST", 401: "NOT_AUTHENTICATED", 403: "PERMISSION_DENIED",
    404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 409: "CONFLICT",
    413: "FILE_TOO_LARGE", 415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR", 429: "TOO_MANY_REQUESTS",
}


def error_response(status: int, code: str, message: str, fields=None, headers=None):
    response = jsonify(error={
        "code": code,
        "message": message,
        "fields": fields,
        "correlation_id": str(g.get("correlation_id", "")),
    })
    response.status_code = status
    for name, value in (headers or {}).items():
        response.headers[name] = value
    return response


def flat_fields(messages) -> dict[str, list[str]]:
    """One shape for every field error: {"email": [...], "items.0.name": [...]}.

    Input checks group messages by where the data came from ("json", "query").
    Problems with the request as a whole are under "_schema".
    """
    result: dict[str, list[str]] = {}

    def add(path: str, value) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                add(path if key == "_schema" else f"{path}.{key}".strip("."), inner)
        else:
            texts = value if isinstance(value, (list, tuple)) else [value]
            result.setdefault(path or "_schema", []).extend(str(text) for text in texts)

    for group in messages.values():
        add("", group)
    return result


def too_many_requests() -> str:
    from app.extensions import limiter

    limit = limiter.current_limit
    # reset_at is rounded up to a whole second, hence the 1.
    minutes = math.ceil((limit.reset_at - time.time() - 1) / 60) if limit else 0
    if minutes < 1:
        return "Too many attempts. Wait a little and try again."
    return f"Too many attempts. Try again in {minutes} minute{'s' if minutes > 1 else ''}."


class ClayoxApi(Api):
    ERROR_SCHEMA = ErrorResponse

    def _register_error_handlers(self):
        app = self._app
        app.register_error_handler(HTTPException, self.handle_http_exception)
        app.register_error_handler(AppError, self._app_error)
        app.register_error_handler(IntegrityError, self._integrity_error)
        app.register_error_handler(StaleDataError, self._stale_data)
        app.register_error_handler(Exception, self._unexpected)

    def handle_http_exception(self, error):
        # Redirects and similar are already complete responses.
        if error.code is None or error.code < 400:
            return error
        data = getattr(error, "data", None) or {}
        fields = flat_fields(data["messages"]) if data.get("messages") else None
        message = "Some fields are not valid." if fields else error.description
        if error.code == 429:
            message = too_many_requests()
        headers = dict(data.get("headers") or {})
        # Keep headers such as Allow (405) and Retry-After (429).
        headers |= {k: v for k, v in error.get_headers() if k != "Content-Type"}
        code = HTTP_CODES.get(error.code, "HTTP_ERROR")
        return error_response(error.code, code, message, fields, headers)

    @staticmethod
    def _app_error(error):
        return error_response(error.status, error.code, error.message, error.fields)

    @staticmethod
    def _integrity_error(error):
        # Only the constraint name is logged: the full error contains row values.
        diagnostics = getattr(error.orig, "diag", None)
        constraint = getattr(diagnostics, "constraint_name", None)
        log.warning("database constraint refused a change", extra={"constraint": constraint})
        return error_response(
            409, "DATA_CONFLICT", "This conflicts with existing data, so it was not saved."
        )

    @staticmethod
    def _stale_data(error):
        return error_response(409, Conflict.code, Conflict.message)

    @staticmethod
    def _unexpected(error):
        log.exception("unexpected error")
        return error_response(500, "SERVER_ERROR", "Something went wrong on the server.")
