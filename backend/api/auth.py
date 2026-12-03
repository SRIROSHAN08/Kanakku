import logging
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, EmailStr, Field

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.config import COOKIE_SECURE, JWT_EXPIRE_MINUTES
from backend.core.database import record_event, utc_now
from backend.core.security import create_access_token, hash_password, new_csrf_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["authentication"])
logger = logging.getLogger("kanakku.auth")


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
