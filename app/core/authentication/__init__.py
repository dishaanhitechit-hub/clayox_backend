"""Who is calling? Checked against the database on every request."""
from functools import wraps

from flask import g, request
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.common.errors import AuthenticationError, PermissionDenied
from app.core.authentication import sessions, tokens
from app.core.tenant_management import scope
from app.extensions import db
from app.models.user_session import UserSession


def authenticate() -> None:
    """Set g.user and g.session, or refuse the request."""
    if "user" in g:
        return
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthenticationError
    claims = tokens.decode(token.strip(), "access")
    session = db.session.scalar(
        select(UserSession).where(UserSession.id == claims["sid"])
        .options(joinedload(UserSession.user))
    )
    if not sessions.is_valid(session) or not session.user.is_active:
        raise AuthenticationError("Your sign-in has ended.", code="SESSION_ENDED")
    sessions.confirm(session, claims.get("gen", 0))
    g.session = session
    g.user = session.user
    scope.set_scope(scope.EVERYTHING if g.user.is_super_admin else (), g.user.id)


def require_auth(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        authenticate()
        return view(*args, **kwargs)
    return wrapper


def require_super_admin(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        authenticate()
        if not g.user.is_super_admin:
            raise PermissionDenied
        return view(*args, **kwargs)
    return wrapper
