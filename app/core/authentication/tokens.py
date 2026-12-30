"""Signed tokens. A token is only valid while its session row is valid."""
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from flask import current_app

from app.common.errors import AuthenticationError

ACCESS_LIFETIME = timedelta(minutes=15)
ISSUER = "clayox"


def access_token(session) -> str:
    return _encode(session, "access", datetime.now(UTC) + ACCESS_LIFETIME,
                   gen=session.generation)


def refresh_token(session) -> str:
    return _encode(session, "refresh", session.expires_at, gen=session.generation)


def _encode(session, kind: str, expires_at: datetime, **claims) -> str:
    return jwt.encode({
        "iss": ISSUER, "type": kind, "sid": str(session.id),
        "iat": datetime.now(UTC), "exp": expires_at, **claims,
    }, current_app.config["SECRET_KEY"], algorithm="HS256")


def decode(token: str, kind: str) -> dict:
    try:
        claims = jwt.decode(
            token, current_app.config["SECRET_KEY"], algorithms=["HS256"],
            issuer=ISSUER, options={"require": ["exp", "sid", "type"]},
        )
        claims["sid"] = uuid.UUID(claims["sid"])
    except jwt.ExpiredSignatureError:
        raise AuthenticationError("Your sign-in has expired.", code="TOKEN_EXPIRED") from None
    except (jwt.InvalidTokenError, ValueError):
        raise AuthenticationError from None
    if claims["type"] != kind:
        raise AuthenticationError
    return claims
