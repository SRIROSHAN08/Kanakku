import logging
import secrets
import sqlite3
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from starlette.responses import RedirectResponse

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.config import (
    COOKIE_SECURE,
    FRONTEND_ORIGINS,
    JWT_EXPIRE_MINUTES,
    OAUTH_CLIENT_ID,
    OAUTH_CLIENT_SECRET,
    OAUTH_FRONTEND_URL,
    OAUTH_REDIRECT_URI,
)
from backend.core.database import record_event, utc_now
from backend.core.security import create_access_token, hash_password, new_csrf_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["authentication"])
logger = logging.getLogger("kanakku.auth")
GOOGLE_STATE_COOKIE = "kanakku_google_state"
GOOGLE_RETURN_COOKIE = "kanakku_google_return"


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Registration(Credentials):
    password: str = Field(min_length=12, max_length=128)


def set_session(response: Response, user_id: int) -> None:
    response.set_cookie(
        "kanakku_access",
        create_access_token(user_id),
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        "kanakku_csrf",
        new_csrf_token(),
        httponly=False,
        secure=COOKIE_SECURE,
        samesite="strict",
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )


def clear_session(response: Response) -> None:
    response.delete_cookie("kanakku_access", path="/", secure=COOKIE_SECURE, httponly=True, samesite="strict")
    response.delete_cookie("kanakku_csrf", path="/", secure=COOKIE_SECURE, samesite="strict")


def google_redirect_uri(request: Request) -> str:
    return OAUTH_REDIRECT_URI or str(request.url_for("google_callback"))


def google_frontend_origin(request: Request) -> str:
    if OAUTH_FRONTEND_URL in FRONTEND_ORIGINS:
        return OAUTH_FRONTEND_URL
    referer = request.headers.get("referer", "")
    parsed = urlsplit(referer)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
    if origin in FRONTEND_ORIGINS:
        return origin
    return FRONTEND_ORIGINS[0].rstrip("/")


def google_frontend_url(request: Request, reason: str | None = None) -> str:
    origin = request.cookies.get(GOOGLE_RETURN_COOKIE, "")
    if origin not in FRONTEND_ORIGINS and (not OAUTH_FRONTEND_URL or origin != OAUTH_FRONTEND_URL):
        origin = google_frontend_origin(request)
    if reason:
        return f"{origin}/?{urlencode({'auth_error': reason})}"
    return f"{origin}/"


def clear_google_cookies(response: RedirectResponse) -> None:
    for cookie_name in (GOOGLE_STATE_COOKIE, GOOGLE_RETURN_COOKIE):
        response.delete_cookie(
            cookie_name,
            path="/api/auth/google/callback",
            secure=COOKIE_SECURE,
            httponly=True,
            samesite="lax",
        )


def google_auth_error(request: Request, reason: str) -> RedirectResponse:
    response = RedirectResponse(google_frontend_url(request, reason), status_code=status.HTTP_303_SEE_OTHER)
    clear_google_cookies(response)
    return response


@router.get("/providers")
def providers() -> dict[str, bool]:
    return {"google": bool(OAUTH_CLIENT_ID and OAUTH_CLIENT_SECRET)}


@router.get("/google/start")
def google_start(request: Request) -> RedirectResponse:
    if not OAUTH_CLIENT_ID or not OAUTH_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    state = secrets.token_urlsafe(32)
    query = urlencode(
        {
            "client_id": OAUTH_CLIENT_ID,
            "redirect_uri": google_redirect_uri(request),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    redirect = RedirectResponse(
        f"https://accounts.google.com/o/oauth2/v2/auth?{query}",
        status_code=status.HTTP_302_FOUND,
    )
    redirect.set_cookie(
        GOOGLE_STATE_COOKIE,
        state,
        max_age=600,
        secure=COOKIE_SECURE,
        httponly=True,
        samesite="lax",
        path="/api/auth/google/callback",
    )
    redirect.set_cookie(
        GOOGLE_RETURN_COOKIE,
        google_frontend_origin(request),
        max_age=600,
        secure=COOKIE_SECURE,
        httponly=True,
        samesite="lax",
        path="/api/auth/google/callback",
    )
    return redirect


@router.get("/google/callback", name="google_callback")
def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    connection: sqlite3.Connection = Depends(get_connection),
) -> RedirectResponse:
    expected_state = request.cookies.get(GOOGLE_STATE_COOKIE)
    if error:
        return google_auth_error(request, "google_cancelled" if error == "access_denied" else "google_failed")
    if not code or not state or not expected_state or not secrets.compare_digest(state, expected_state):
        logger.warning(
            "google_login_rejected",
            extra={"event_type": "google_login_rejected", "oauth_stage": "state", "failure_reason": "invalid_state"},
        )
        return google_auth_error(request, "google_failed")

    oauth_stage = "token_exchange"
    try:
        with httpx.Client(timeout=10) as client:
            token_response = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": OAUTH_CLIENT_ID,
                    "client_secret": OAUTH_CLIENT_SECRET,
                    "redirect_uri": google_redirect_uri(request),
                    "grant_type": "authorization_code",
                },
                headers={"Accept": "application/json"},
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            if not isinstance(token_data, dict):
                raise ValueError("Google returned an invalid token response")
            access_token = token_data.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                raise ValueError("Google did not return an access token")
            oauth_stage = "userinfo"
            profile_response = client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
            profile_response.raise_for_status()
            profile = profile_response.json()
    except httpx.HTTPStatusError as error:
        logger.warning(
            "google_identity_verification_failed",
            extra={
                "event_type": "google_login_rejected",
                "oauth_stage": oauth_stage,
                "failure_reason": "provider_rejected_request",
                "provider_status": error.response.status_code,
            },
        )
        return google_auth_error(request, "google_failed")
    except (httpx.RequestError, ValueError):
        logger.warning(
            "google_identity_verification_failed",
            extra={
                "event_type": "google_login_rejected",
                "oauth_stage": oauth_stage,
                "failure_reason": "provider_request_failed",
            },
        )
        return google_auth_error(request, "google_failed")

    if not isinstance(profile, dict):
        logger.warning(
            "google_identity_verification_failed",
            extra={
                "event_type": "google_login_rejected",
                "oauth_stage": "userinfo",
                "failure_reason": "invalid_profile",
            },
        )
        return google_auth_error(request, "google_failed")
    subject = profile.get("sub")
    email = profile.get("email")
    if (
        not isinstance(subject, str)
        or not subject
        or not isinstance(email, str)
        or not email
        or profile.get("email_verified") is not True
    ):
        logger.warning(
            "google_identity_verification_failed",
            extra={
                "event_type": "google_login_rejected",
                "oauth_stage": "userinfo",
                "failure_reason": "missing_identity_or_unverified_email",
            },
        )
        return google_auth_error(request, "google_failed")

    email = email.strip().lower()
    try:
        with connection:
            user = connection.execute(
                "SELECT id, email, role, is_active FROM users WHERE google_sub = ?",
                (subject,),
            ).fetchone()
            if user is None:
                user = connection.execute(
                    "SELECT id, email, role, is_active, google_sub FROM users WHERE email = ?",
                    (email,),
                ).fetchone()
                if user is not None:
                    if not user["is_active"]:
                        return google_auth_error(request, "google_failed")
                    if user["google_sub"] and user["google_sub"] != subject:
                        logger.warning(
                            "google_account_link_conflict",
                            extra={
                                "event_type": "google_login_rejected",
                                "oauth_stage": "account_link",
                                "failure_reason": "email_already_linked_to_another_google_account",
                            },
                        )
                        return google_auth_error(request, "google_failed")
                    connection.execute(
                        "UPDATE users SET google_sub = ? WHERE id = ? AND google_sub IS NULL",
                        (subject, user["id"]),
                    )
                else:
                    cursor = connection.execute(
                        """
                        INSERT INTO users (email, password_hash, google_sub, role, created_at)
                        VALUES (?, ?, ?, 'user', ?) ON CONFLICT DO NOTHING RETURNING id
                        """,
                        (email, hash_password(secrets.token_urlsafe(48)), subject, utc_now()),
                    )
                    inserted = cursor.fetchone()
                    user = connection.execute(
                        "SELECT id, email, role, is_active FROM users WHERE google_sub = ?",
                        (subject,),
                    ).fetchone()
                    if user is None and inserted is None:
                        logger.warning(
                            "google_account_creation_conflict",
                            extra={
                                "event_type": "google_login_rejected",
                                "oauth_stage": "account_creation",
                                "failure_reason": "account_conflict",
                            },
                        )
                        return google_auth_error(request, "google_failed")
            if user is None or not user["is_active"]:
                return google_auth_error(request, "google_failed")
            record_event(connection, user["id"], "google_login")
    except sqlite3.IntegrityError:
        logger.warning(
            "google_account_link_conflict",
            extra={
                "event_type": "google_login_rejected",
                "oauth_stage": "account_link",
                "failure_reason": "database_unique_constraint",
            },
        )
        return google_auth_error(request, "google_failed")

    redirect = RedirectResponse(google_frontend_url(request), status_code=status.HTTP_303_SEE_OTHER)
    clear_google_cookies(redirect)
    set_session(redirect, user["id"])
    logger.info("google_login_succeeded", extra={"user_id": user["id"], "event_type": "google_login"})
    return redirect


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: Registration, response: Response, connection: sqlite3.Connection = Depends(get_connection)) -> dict:
    email = str(payload.email).strip().lower()
    with connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO users (email, password_hash, role, created_at)
                VALUES (?, ?, 'user', ?) RETURNING id
                """,
                (email, hash_password(payload.password), utc_now()),
            )
        except sqlite3.IntegrityError as error:
            raise HTTPException(status_code=409, detail="An account with this email already exists") from error
        user_id = cursor.fetchone()["id"]
        record_event(connection, user_id, "account_registered")
    set_session(response, user_id)
    logger.info("account_registered", extra={"user_id": user_id, "event_type": "account_registered"})
    return {"id": user_id, "email": email, "role": "user"}


@router.post("/login")
def login(payload: Credentials, response: Response, connection: sqlite3.Connection = Depends(get_connection)) -> dict:
    email = str(payload.email).strip().lower()
    user = connection.execute(
        "SELECT id, email, password_hash, role, is_active FROM users WHERE email = ?",
        (email,),
    ).fetchone()
    if not user or not verify_password(payload.password, user["password_hash"]) or not user["is_active"]:
        with connection:
            connection.execute(
                """
                INSERT INTO audit_events (user_id, event_type, metadata_json, created_at)
                VALUES (NULL, 'login_rejected', '{}', ?)
                """,
                (utc_now(),),
            )
        logger.warning("login_rejected", extra={"event_type": "login_rejected"})
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    with connection:
        record_event(connection, user["id"], "login")
    set_session(response, user["id"])
    logger.info("login_succeeded", extra={"user_id": user["id"], "event_type": "login"})
    return {"id": user["id"], "email": user["email"], "role": user["role"]}


@router.post("/logout")
def logout(
    response: Response,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        record_event(connection, user["id"], "logout")
    clear_session(response)
    return {"status": "signed_out"}


@router.get("/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return {key: user[key] for key in ("id", "email", "role", "created_at")}
