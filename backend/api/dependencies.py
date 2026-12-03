import secrets
import sqlite3

from fastapi import Cookie, Depends, Header, HTTPException, Request, status

from backend.core.database import connect
from backend.core.security import decode_access_token


def get_connection():
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()


def get_current_user(
    access_token: str | None = Cookie(default=None, alias="kanakku_access"),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    if not access_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Please sign in")
    user_id = decode_access_token(access_token)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired; please sign in again")
    user = connection.execute(
        "SELECT id, email, role, is_active, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not user or not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is unavailable")
    return dict(user)


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required")
    return user


def require_csrf(
    request: Request,
    csrf_cookie: str | None = Cookie(default=None, alias="kanakku_csrf"),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"} or request.url.path in {
        "/api/auth/login",
        "/api/auth/register",
    }:
        return
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing CSRF token")


def current_user_with_csrf(
    user: dict = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> dict:
    return user
