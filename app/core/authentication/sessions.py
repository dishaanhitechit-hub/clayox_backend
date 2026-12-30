"""Create, refresh and end signed-in sessions. Callers commit."""
from datetime import UTC, datetime, timedelta

from flask import request
from sqlalchemy import select, update

from app.extensions import db
from app.models.password_token import PasswordToken
from app.models.user import User
from app.models.user_session import UserSession

IDLE_LIFETIME = timedelta(days=30)
MAX_LIFETIME = timedelta(days=90)
# A second tab may send the last token again.
REUSE_GRACE = timedelta(seconds=10)


def start(user: User, client: str) -> UserSession:
    now = datetime.now(UTC)
    session = UserSession(
        user_id=user.id, client=client, created_at=now, refreshed_at=now,
        expires_at=now + IDLE_LIFETIME, ip_address=request.remote_addr,
        user_agent=(request.user_agent.string or "")[:300] or None,
    )
    db.session.add(session)
    db.session.flush()
    return session


def is_valid(session: UserSession | None) -> bool:
    return (session is not None and session.revoked_at is None
            and session.expires_at > datetime.now(UTC))


def lock(session_id) -> UserSession | None:
    return db.session.scalar(
        select(UserSession).where(UserSession.id == session_id)
        .with_for_update().execution_options(populate_existing=True)
    )


def rotate(session: UserSession, generation: int) -> bool:
    """Exchange a refresh token. False means an old token was used again."""
    now = datetime.now(UTC)
    if generation == session.generation:
        session.generation += 1
        session.refreshed_at = now
        session.expires_at = min(now + IDLE_LIFETIME, session.created_at + MAX_LIFETIME)
        return True
    if generation != session.generation - 1:
        return False
    # The reply with the new token may never have arrived. Until the device uses
    # what it was sent, the previous token still works.
    return (session.confirmed_generation < session.generation
            or now - session.refreshed_at <= REUSE_GRACE)


def confirm(session: UserSession, generation: int) -> bool:
    """The device used an access token, so it also has the refresh token sent with it.

    Returns True when this was new, and saved. Usually once per 15 minutes.
    """
    if not session.confirmed_generation < generation <= session.generation:
        return False
    db.session.execute(update(UserSession).where(
        UserSession.id == session.id, UserSession.confirmed_generation < generation
    ).values(confirmed_generation=generation).execution_options(synchronize_session=False))
    db.session.commit()
    return True


def revoke(session: UserSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        session.revoked_reason = reason


def revoke_all(user_id, reason: str, keep_id=None) -> None:
    statement = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep_id:
        statement = statement.where(UserSession.id != keep_id)
    db.session.execute(statement.values(revoked_at=datetime.now(UTC), revoked_reason=reason))


def password_changed(user: User, keep_id=None) -> None:
    """Sign out other devices and cancel every open password link."""
    revoke_all(user.id, "password_changed", keep_id)
    db.session.execute(
        update(PasswordToken)
        .where(PasswordToken.user_id == user.id, PasswordToken.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )
