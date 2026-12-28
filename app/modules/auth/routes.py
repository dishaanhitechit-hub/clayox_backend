from flask import current_app, g, jsonify, request
from flask_limiter.util import get_remote_address
from flask_smorest import Blueprint

from app.common.schemas import DONE, Done, data_of
from app.core.authentication import require_auth
from app.core.authentication.tokens import ACCESS_LIFETIME, access_token, refresh_token
from app.extensions import limiter
from app.modules.auth import service
from app.modules.auth.schemas import (
    ChangePasswordInput, ForgotPasswordInput, LoginInput, MeOutput, RefreshInput,
    ResetPasswordInput, SessionOutput, TokensOutput,
)

blp = Blueprint("auth", __name__, url_prefix="/api/auth", description="Sign-in and sessions")
COOKIE = "clayox_refresh"
COOKIE_PATH = "/api/auth"


def _email_key() -> str:
    body = request.get_json(silent=True)
    email = body.get("email") if isinstance(body, dict) else None
    return f"email:{str(email).strip().lower()[:254]}"


def _email_and_ip_key() -> str:
    return f"{_email_key()}|{get_remote_address()}"


def _failed(response) -> bool:
    return response.status_code == 401


def _signed_in(session):
    """Web gets the refresh token as an HttpOnly cookie, mobile in the body."""
    data = {
        "access_token": access_token(session),
        "expires_in": int(ACCESS_LIFETIME.total_seconds()),
    }
    if session.client == "mobile":
        return jsonify(data=data | {"refresh_token": refresh_token(session)})
    response = jsonify(data=data)
    response.set_cookie(
        COOKIE, refresh_token(session), expires=session.expires_at, path=COOKIE_PATH,
        httponly=True, samesite="Strict", secure=current_app.config["COOKIE_SECURE"],
    )
    return response


@blp.post("/login")
@limiter.limit("10 per 15 minutes", key_func=_email_and_ip_key, deduct_when=_failed)
@limiter.limit("100 per hour", key_func=_email_key, deduct_when=_failed)
@limiter.limit("50 per 15 minutes", deduct_when=_failed)
@blp.arguments(LoginInput)
@blp.response(200, data_of(TokensOutput))
def login(data):
    return _signed_in(service.login(**data))


@blp.post("/refresh")
@blp.arguments(RefreshInput)
@blp.response(200, data_of(TokensOutput))
def refresh(data):
    """Exchange the refresh token for new tokens. Each one works once."""
    return _signed_in(service.refresh(data["refresh_token"] or request.cookies.get(COOKIE)))


@blp.post("/logout")
@blp.arguments(RefreshInput)
@blp.response(200, data_of(Done))
def logout(data):
    access = request.headers.get("Authorization", "").partition(" ")[2].strip()
    service.logout(access, data["refresh_token"] or request.cookies.get(COOKIE))
    response = jsonify(DONE)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    return response


@blp.post("/logout-all")
@require_auth
@blp.response(200, data_of(Done))
def logout_all():
    service.logout_all(g.user)
    return DONE


@blp.post("/forgot-password")
@limiter.limit("5 per 15 minutes", key_func=_email_key)
@limiter.limit("20 per 15 minutes")
@blp.arguments(ForgotPasswordInput)
@blp.response(202, data_of(Done))
def forgot_password(data):
    """Same answer whether or not the email has an account."""
    service.request_reset(data["email"])
    return DONE


@blp.post("/reset-password")
@limiter.limit("20 per 15 minutes")
@blp.arguments(ResetPasswordInput)
@blp.response(200, data_of(Done))
def reset_password(data):
    """Choose a password with the token from an invitation or reset link."""
    service.reset_password(**data)
    return DONE


@blp.post("/change-password")
@limiter.limit("20 per 15 minutes")
@require_auth
@blp.arguments(ChangePasswordInput)
@blp.response(200, data_of(Done))
def change_password(data):
    """Other devices are signed out."""
    service.change_password(
        g.user, g.session, data["current_password"], data["new_password"]
    )
    return DONE


@blp.get("/me")
@require_auth
@blp.response(200, data_of(MeOutput))
def me():
    return {"data": service.profile(g.user)}


@blp.get("/sessions")
@require_auth
@blp.response(200, data_of(SessionOutput, many=True))
def sessions():
    return {"data": service.list_sessions(g.user, g.session)}


@blp.delete("/sessions/<uuid:session_id>")
@require_auth
@blp.response(200, data_of(Done))
def end_session(session_id):
    service.end_session(g.user, session_id)
    return DONE
