"""The API object: consistent errors for every endpoint, plus OpenAPI output."""
import logging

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
        fields = data.get("messages")
        message = "Some fields are not valid." if fields else error.description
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
            409, "CONFLICT", "This conflicts with existing data, so it was not saved."
        )

    @staticmethod
    def _stale_data(error):
        return error_response(409, Conflict.code, Conflict.message)

    @staticmethod
    def _unexpected(error):
        log.exception("unexpected error")
        return error_response(500, "SERVER_ERROR", "Something went wrong on the server.")
