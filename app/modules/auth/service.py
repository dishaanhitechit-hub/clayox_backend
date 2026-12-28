from app.common.errors import AuthenticationError, NotFound, PermissionDenied, ValidationError
from app.core import audit_engine
from app.core.authentication import password_links, passwords, sessions, tokens
from app.core.event_engine import publish
from app.core.tenant_management import scope
from app.extensions import db
from app.models.user import User
from app.models.user_session import UserSession
from app.modules.auth import repository

RESET_REQUESTED = "auth.password_reset_requested"


def login(email: str, password: str, client: str) -> UserSession:
    user = repository.user_by_email(email)
    if not passwords.verify(user.password_hash if user else None, password):
        if user:
            audit_engine.record("auth.login_failed", "user", user.id)
            db.session.commit()
        raise AuthenticationError("The email or password is wrong.", code="LOGIN_FAILED")
    if not user.is_active:
        raise PermissionDenied("This account is locked.", code="ACCOUNT_LOCKED")

    outdated = passwords.needs_rehash(user.password_hash)
    repository.save_login(user, passwords.hash_password(password) if outdated else None)
    session = sessions.start(user, client)
    audit_engine.record("auth.login", "user", user.id, actor_id=user.id)
    db.session.commit()
    return session


def refresh(token: str | None) -> UserSession:
    if not token:
        raise AuthenticationError
    claims = tokens.decode(token, "refresh")
    session = sessions.lock(claims["sid"])
    if not sessions.is_valid(session) or not session.user.is_active:
        raise AuthenticationError("Your sign-in has ended.", code="SESSION_ENDED")
    if not sessions.rotate(session, claims.get("gen", 0)):
        # Someone else may hold a copy of this token, so nobody keeps the session.
        sessions.revoke(session, "token_reuse")
        audit_engine.record("auth.token_reuse", "user", session.user_id,
                            actor_id=session.user_id)
        db.session.commit()
        raise AuthenticationError("Your sign-in has ended.", code="SESSION_ENDED")
    db.session.commit()
    return session


def logout(access: str | None, refresh_value: str | None) -> None:
    """Works with either token, and never fails: the user wanted to leave."""
    for token, kind in ((access, "access"), (refresh_value, "refresh")):
        if not token:
            continue
        try:
            session = sessions.lock(tokens.decode(token, kind)["sid"])
        except AuthenticationError:
            continue
        if session and session.revoked_at is None:
            sessions.revoke(session, "logout")
            audit_engine.record("auth.logout", "user", session.user_id,
                                actor_id=session.user_id)
    db.session.commit()


def logout_all(user: User) -> None:
    sessions.revoke_all(user.id, "logout_all")
    audit_engine.record("auth.logout_all", "user", user.id)
    db.session.commit()


def list_sessions(user: User, current: UserSession) -> list[dict]:
    names = ("id", "client", "ip_address", "user_agent", "created_at", "refreshed_at")
    return [
        {name: getattr(row, name) for name in names} | {"is_current": row.id == current.id}
        for row in repository.active_sessions(user.id)
    ]


def end_session(user: User, session_id) -> None:
    session = sessions.lock(session_id)
    if session is None or session.user_id != user.id:
        raise NotFound
    sessions.revoke(session, "ended_by_user")
    audit_engine.record("auth.session_ended", "user", user.id)
    db.session.commit()


def request_reset(email: str) -> None:
    # Always the same work, so the reply does not show whether the email exists.
    publish(RESET_REQUESTED, {"email": email})
    db.session.commit()


def reset_password(token: str, password: str) -> None:
    user = password_links.redeem(token)
    passwords.check_rules(password, user)
    _set_password(user, password)
    audit_engine.record("auth.password_set", "user", user.id, actor_id=user.id)
    db.session.commit()


def change_password(user: User, session: UserSession, current: str, new: str) -> None:
    if not passwords.verify(user.password_hash, current):
        raise ValidationError(fields={"current_password": ["This password is wrong."]})
    passwords.check_rules(new, user, "new_password")
    _set_password(user, new, keep_id=session.id)
    audit_engine.record("auth.password_changed", "user", user.id)
    db.session.commit()


def _set_password(user: User, password: str, keep_id=None) -> None:
    user.password_hash = passwords.hash_password(password)
    sessions.password_changed(user, keep_id)


def profile(user: User) -> dict:
    memberships = repository.active_memberships(user.id)
    scope.set_scope([company.id for _, company in memberships], user.id)
    companies = {
        membership.id: {
            "id": company.id, "code": company.code, "name": company.name,
            "is_company_admin": membership.is_company_admin, "projects": [],
        }
        for membership, company in memberships
    }
    for membership_id, project in repository.member_projects(companies):
        companies[membership_id]["projects"].append(project)
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "phone": user.phone, "is_super_admin": user.is_super_admin,
        "companies": list(companies.values()),
    }
