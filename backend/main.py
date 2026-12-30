from contextlib import asynccontextmanager
import logging
from pathlib import Path
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.admin import router as admin_router
from backend.api.announcements import router as announcements_router
from backend.api.analyzer import router as analyzer_router
from backend.api.auth import router as auth_router
from backend.api.entries import router as entries_router
from backend.api.history import router as history_router
from backend.api.shared_expenses import router as shared_expenses_router
from backend.api.telemetry import router as telemetry_router
from backend.api.trips import router as trips_router
from backend.core.config import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    AI_API_KEY,
    AI_API_URL,
    AI_MODEL,
    APP_ENV,
    FRONTEND_ORIGINS,
    JWT_SECRET,
    JWT_SECRET_CONFIGURED,
    OAUTH_CLIENT_ID,
    OAUTH_CLIENT_SECRET,
    AI_INPUT_COST_PER_1M,
    AI_OUTPUT_COST_PER_1M,
)
from backend.core.database import connect, initialize_database, utc_now
from backend.core.logging_config import configure_logging
from backend.core.security import hash_password

configure_logging()
logger = logging.getLogger("kanakku.http")


@asynccontextmanager
async def lifespan(_: FastAPI):
    startup()
    yield


app = FastAPI(title="Kanakku API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "request_failed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": 500,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        raise
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request_completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        },
    )
    return response


def startup() -> None:
    if APP_ENV == "production" and (not JWT_SECRET_CONFIGURED or len(JWT_SECRET) < 32):
        raise RuntimeError("KANAKKU_JWT_SECRET must be set to at least 32 characters in production")
    if (ADMIN_EMAIL and not ADMIN_PASSWORD) or (ADMIN_PASSWORD and not ADMIN_EMAIL):
        raise RuntimeError("Set both KANAKKU_ADMIN_EMAIL and KANAKKU_ADMIN_PASSWORD to bootstrap the admin")
    if bool(OAUTH_CLIENT_ID) != bool(OAUTH_CLIENT_SECRET):
        raise RuntimeError("Set both OAUTH_CLIENT_ID and OAUTH_CLIENT_SECRET, or leave both blank")
    if ADMIN_PASSWORD and len(ADMIN_PASSWORD) < 8:
        raise RuntimeError("KANAKKU_ADMIN_PASSWORD must contain at least 8 characters")
    ai_configuration = (AI_API_URL, AI_API_KEY, AI_MODEL)
    if any(ai_configuration) and not all(ai_configuration):
        raise RuntimeError("Set AI_API_URL, AI_API_KEY, and AI_MODEL together, or leave all three blank")
    if AI_INPUT_COST_PER_1M < 0 or AI_OUTPUT_COST_PER_1M < 0:
        raise RuntimeError("AI token cost rates must be zero or greater")
    if not JWT_SECRET_CONFIGURED:
        logger.warning(
            "KANAKKU_JWT_SECRET is unset; development sessions will expire when the process restarts"
        )

    initialize_database()
    with connect() as connection:
        admin = connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        if not admin and ADMIN_EMAIL and ADMIN_PASSWORD:
            cursor = connection.execute(
                """
                INSERT INTO users (email, password_hash, role, created_at)
                VALUES (?, ?, 'admin', ?)
                ON CONFLICT (email) DO NOTHING
                RETURNING id
                """,
                (ADMIN_EMAIL, hash_password(ADMIN_PASSWORD), utc_now()),
            )
            inserted_admin = cursor.fetchone()
            if inserted_admin:
                admin_id = inserted_admin["id"]
                connection.execute(
                    """
                    INSERT INTO audit_events (user_id, event_type, metadata_json, created_at)
                    VALUES (?, 'admin_bootstrapped', '{}', ?)
                    """,
                    (admin_id, utc_now()),
                )
                logger.info("admin_bootstrapped", extra={"user_id": admin_id, "event_type": "admin_bootstrapped"})
            admin = connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
            if not admin:
                raise RuntimeError("The configured bootstrap email already belongs to a non-admin account")
        if not admin and APP_ENV == "production":
            raise RuntimeError("Configure KANAKKU_ADMIN_EMAIL and KANAKKU_ADMIN_PASSWORD to bootstrap the first admin")
        if admin:
            connection.execute(
                "UPDATE entries SET user_id = ? WHERE user_id IS NULL",
                (admin["id"],),
            )


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(announcements_router)
app.include_router(entries_router)
app.include_router(history_router)
app.include_router(shared_expenses_router)
app.include_router(trips_router)
app.include_router(analyzer_router)
app.include_router(telemetry_router)
app.include_router(admin_router)

FRONTEND_DIST = Path(__file__).resolve().parents[1] / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"

if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


@app.get("/", include_in_schema=False)
def frontend() -> FileResponse:
    if not FRONTEND_INDEX.is_file():
        raise HTTPException(status_code=404, detail="Frontend build is not available")
    return FileResponse(FRONTEND_INDEX)
