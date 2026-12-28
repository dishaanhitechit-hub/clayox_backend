"""One-time links for choosing a password. Nobody else ever knows the password."""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from flask import current_app
from sqlalchemy import select

from app.common.errors import ValidationError
from app.extensions import db
from app.models.password_token import PasswordToken
from app.models.user import User

INVITE_LIFETIME = timedelta(hours=72)
RESET_LIFETIME = timedelta(hours=1)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(user: User, lifetime: timedelta) -> dict:
    """Add a link to the current transaction. The caller commits."""
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + lifetime
    db.session.add(PasswordToken(
        user_id=user.id, token_hash=_hash(token), expires_at=expires_at
    ))
    # After '#', browsers do not send the token to servers or in Referer headers.
    url = f"{current_app.config['FRONTEND_URL']}/set-password#token={token}"
    return {"url": url, "expires_at": expires_at}


def redeem(token: str) -> User:
    """Lock and check a token. Setting the password then uses it up."""
    row = db.session.scalar(
        select(PasswordToken).where(PasswordToken.token_hash == _hash(token))
        .with_for_update()
    )
    user = db.session.get(User, row.user_id) if row else None
    if (row is None or row.used_at or row.expires_at <= datetime.now(UTC)
            or not user.is_active):
        raise ValidationError(
            "This link is no longer valid. Ask for a new one.", code="LINK_INVALID"
        )
    return user
