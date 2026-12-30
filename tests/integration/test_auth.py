import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select, update

from app.core.event_engine.worker import process_next
from app.extensions import db
from app.models.audit_log import AuditLog
from app.models.outbox_event import OutboxEvent
from app.models.password_token import PasswordToken
from app.models.user_session import UserSession
from tests.helpers import PASSWORD, Caller, add_user, set_password, token_from


@pytest.fixture
def user(app, acme):
    return add_user(app, acme.admin)


def refresh(client, token):
    return client.post("/api/auth/refresh", json={"refresh_token": token})


def age_last_refresh(app, user):
    """Move past the short period in which the previous token is still accepted."""
    with app.app_context():
        db.session.execute(update(UserSession).where(UserSession.user_id == user.id)
                           .values(refreshed_at=datetime.now(UTC) - timedelta(minutes=1)))
        db.session.commit()


def test_login_failure_is_the_same_for_unknown_email_and_wrong_password(client, user):
    replies = [client.post("/api/auth/login", json={"email": email, "password": "wrong"})
               for email in (user.email, "nobody@example.com")]
    assert [r.status_code for r in replies] == [401, 401]
    bodies = [{**r.json["error"], "correlation_id": ""} for r in replies]
    assert bodies[0] == bodies[1]


def test_email_is_not_case_sensitive(app, user):
    assert Caller(app, f"  {user.email.upper()} ").ok("GET", "auth/me")["email"] == user.email


def test_repeated_wrong_passwords_are_limited(client, user):
    bad = {"email": user.email, "password": "wrong"}
    statuses = [client.post("/api/auth/login", json=bad).status_code for _ in range(11)]
    assert statuses == [401] * 10 + [429]
    # Guessing must stop even if the next guess would be right.
    good = {"email": user.email, "password": PASSWORD}
    assert client.post("/api/auth/login", json=good).status_code == 429


def test_successful_logins_are_not_limited(app, user):
    for _ in range(12):
        Caller(app, user.email)


def test_me_lists_only_own_companies(acme):
    me = acme.user.ok("GET", "auth/me")
    assert [c["id"] for c in me["companies"]] == [acme.id]
    assert "password_hash" not in json.dumps(me)


def test_web_keeps_refresh_token_in_a_protected_cookie(app, user):
    web = Caller(app, user.email, client="web")
    assert "refresh_token" not in web.tokens
    reply = web.http.post("/api/auth/refresh", json={})
    assert reply.status_code == 200
    cookie = reply.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/api/auth" in cookie
    assert web.http.post("/api/auth/refresh").status_code == 200  # no body at all
    assert web.http.post("/api/auth/logout").status_code == 200
    assert web.http.post("/api/auth/refresh").status_code == 401
    assert web("GET", "auth/me").status_code == 401


def me(client, tokens):
    return client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {tokens['access_token']}"}).status_code


@pytest.mark.parametrize("client_kind", ["mobile", "web"])
def test_lost_refresh_reply_does_not_sign_out(app, user, client_kind):
    """The phone lost its connection before the new token arrived."""
    device = Caller(app, user.email, client=client_kind)
    old = device.tokens.get("refresh_token")
    if client_kind == "web":
        old = device.http.get_cookie("clayox_refresh", path="/api/auth").value
    for _ in range(3):  # and again, and again
        reply = refresh(app.test_client(), old)
        assert reply.status_code == 200
        age_last_refresh(app, user)
    received = reply.json["data"]
    assert me(app.test_client(), received) == 200
    # Now the device has the new token, so the old one can only be a copy.
    assert refresh(app.test_client(), old).status_code == 401
    assert me(app.test_client(), received) == 401


def test_copied_token_is_noticed_even_if_the_thief_is_first(app, client, user):
    old = user.tokens["refresh_token"]
    thief = refresh(client, old).json["data"]
    assert me(client, thief) == 200
    age_last_refresh(app, user)
    assert refresh(client, old).status_code == 401  # the owner's next refresh
    assert me(client, thief) == 401


def test_stolen_refresh_token_ends_the_session(app, client, user):
    old = user.tokens["refresh_token"]
    new = refresh(client, old).json["data"]
    assert me(client, new) == 200
    age_last_refresh(app, user)
    assert refresh(client, old).status_code == 401
    assert refresh(client, new["refresh_token"]).status_code == 401
    assert user("GET", "auth/me").status_code == 401


def test_repeated_refresh_within_seconds_is_accepted(client, user):
    old = user.tokens["refresh_token"]
    assert refresh(client, old).status_code == 200
    again = refresh(client, old)
    assert again.status_code == 200
    assert refresh(client, again.json["data"]["refresh_token"]).status_code == 200


def test_session_expiry_is_checked_in_the_database(app, client, user):
    with app.app_context():
        db.session.execute(update(UserSession).where(UserSession.user_id == user.id)
                           .values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.session.commit()
    assert user("GET", "auth/me").status_code == 401
    assert refresh(client, user.tokens["refresh_token"]).status_code == 401


def test_bad_tokens_are_refused(app, client, user):
    claims = jwt.decode(user.tokens["access_token"], options={"verify_signature": False})
    secret = app.config["SECRET_KEY"]
    past = {**claims, "exp": datetime.now(UTC) - timedelta(seconds=1)}
    bad = [
        "x",
        user.tokens["refresh_token"],  # wrong kind
        jwt.encode(claims, "another-secret-another-secret-123", algorithm="HS256"),
        jwt.encode(claims, None, algorithm="none"),
        jwt.encode(past, secret, algorithm="HS256"),
        jwt.encode({**claims, "sid": "not-a-uuid"}, secret, algorithm="HS256"),
        jwt.encode({k: v for k, v in claims.items() if k != "exp"}, secret, algorithm="HS256"),
    ]
    for token in bad:
        reply = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert reply.status_code == 401, token
    assert refresh(client, user.tokens["access_token"]).status_code == 401


def test_sessions_can_be_seen_and_ended(app, user, acme):
    phone = Caller(app, user.email)
    rows = user.ok("GET", "auth/sessions")
    assert len(rows) == 2 and [r["is_current"] for r in rows].count(True) == 1
    phone_id = next(r["id"] for r in rows if not r["is_current"])
    assert acme.admin("DELETE", f"auth/sessions/{phone_id}").status_code == 404
    user.ok("DELETE", f"auth/sessions/{phone_id}")
    assert phone("GET", "auth/me").status_code == 401
    third = Caller(app, user.email)
    user.ok("POST", "auth/logout-all")
    assert user("GET", "auth/me").status_code == third("GET", "auth/me").status_code == 401


def test_change_password_signs_out_other_devices(app, client, user):
    phone = Caller(app, user.email)
    body = {"current_password": "wrong", "new_password": "a brand new 77"}
    wrong = user("POST", "auth/change-password", body)
    assert wrong.json["error"]["fields"]["current_password"]
    user.ok("POST", "auth/change-password", body | {"current_password": PASSWORD})
    assert user("GET", "auth/me").status_code == 200
    assert phone("GET", "auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD}
                       ).status_code == 401
    Caller(app, user.email, "a brand new 77")


@pytest.mark.parametrize("password", ["short", "aaaaaaaaaaaa", "Password123", "x" * 200])
def test_weak_passwords_are_refused(user, password):
    reply = user("POST", "auth/change-password",
                 {"current_password": PASSWORD, "new_password": password})
    assert reply.status_code == 422
    assert password not in reply.text


def test_password_link_works_once_and_cancels_the_others(app, client, acme, user):
    links = [acme.admin.ok("POST", f"users/{user.id}/password-link") for _ in range(2)]
    set_password(app, links[0], "chosen by me 1")
    for link in links:
        reply = client.post("/api/auth/reset-password",
                            json={"token": token_from(link), "password": "other value 2"})
        assert reply.json["error"]["code"] == "LINK_INVALID"
    assert user("GET", "auth/me").status_code == 401


def test_expired_password_link(app, client, acme, user):
    link = acme.admin.ok("POST", f"users/{user.id}/password-link")
    with app.app_context():
        db.session.execute(update(PasswordToken).where(PasswordToken.user_id == user.id)
                           .values(expires_at=datetime.now(UTC)))
        db.session.commit()
    reply = client.post("/api/auth/reset-password",
                        json={"token": token_from(link), "password": "other value 2"})
    assert reply.json["error"]["code"] == "LINK_INVALID"


def test_forgot_password_through_the_worker(ctx, client, user, monkeypatch):
    sent = []
    monkeypatch.setattr("app.modules.auth.events.send_email",
                        lambda to, subject, body: sent.append((to, body)))
    for email in (user.email, "nobody@example.com"):
        assert client.post("/api/auth/forgot-password", json={"email": email}
                           ).status_code == 202
    while process_next():
        pass
    assert [to for to, _ in sent] == [user.email]
    token = sent[0][1].split("#token=")[1]
    stored = [str(e.payload) for e in db.session.scalars(select(OutboxEvent))]
    assert not any(token in payload for payload in stored)
    set_password(ctx, {"url": sent[0][1]}, "after reset 99")
    Caller(ctx, user.email, "after reset 99")


def test_sign_in_history_is_audited(app, client, user):
    client.post("/api/auth/login", json={"email": user.email, "password": "wrong"})
    with app.app_context():
        actions = db.session.scalars(select(AuditLog.action)
                                     .where(AuditLog.entity_id == user.id)).all()
    assert {"user.added", "auth.password_set", "auth.login", "auth.login_failed"} <= set(actions)
