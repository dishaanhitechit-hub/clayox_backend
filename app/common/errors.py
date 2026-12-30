"""Errors that services raise. The API turns them into one JSON format."""


class AppError(Exception):
    status = 400
    code = "BAD_REQUEST"
    message = "The request could not be processed."

    def __init__(self, message: str | None = None, *, code: str | None = None, fields=None):
        self.message = message or self.message
        self.code = code or self.code
        self.fields = fields
        super().__init__(self.message)


class ValidationError(AppError):
    status = 422
    code = "VALIDATION_ERROR"
    message = "Some fields are not valid."


class AuthenticationError(AppError):
    status = 401
    code = "NOT_AUTHENTICATED"
    message = "Please sign in."


class PermissionDenied(AppError):
    status = 403
    code = "PERMISSION_DENIED"
    message = "You do not have permission to do this."


class NotFound(AppError):
    """Also used for records outside the user's company or project."""

    status = 404
    code = "NOT_FOUND"
    message = "Not found."


class Conflict(AppError):
    """The plain code CONFLICT only ever means: someone else changed this first.
    Every other conflict needs its own code."""

    status = 409
    code = "CONFLICT"
    message = "This was changed by someone else. Reload and try again."
