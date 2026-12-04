import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DATABASE_PATH = Path(os.getenv("KANAKKU_DATABASE", str(ROOT / "backend" / "data" / "kanakku.sqlite3")))
APP_ENV = os.getenv("APP_ENV", "development").lower()
JWT_SECRET = os.getenv("KANAKKU_JWT_SECRET", "") or secrets.token_urlsafe(48)
JWT_SECRET_CONFIGURED = bool(os.getenv("KANAKKU_JWT_SECRET", ""))
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("KANAKKU_JWT_EXPIRE_MINUTES", "45"))
COOKIE_SECURE = APP_ENV == "production" or os.getenv("KANAKKU_COOKIE_SECURE", "").lower() == "true"
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "KANAKKU_FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
ADMIN_EMAIL = os.getenv("KANAKKU_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("KANAKKU_ADMIN_PASSWORD", "")
OAUTH_CLIENT_ID = os.getenv("OAUTH_CLIENT_ID", "").strip()
OAUTH_CLIENT_SECRET = os.getenv("OAUTH_CLIENT_SECRET", "").strip()
OAUTH_REDIRECT_URI = os.getenv("OAUTH_REDIRECT_URI", "").strip()
OAUTH_FRONTEND_URL = os.getenv("OAUTH_FRONTEND_URL", "").strip().rstrip("/")
AI_API_URL = os.getenv("AI_API_URL", "").strip()
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "").strip()
AI_INPUT_COST_PER_1M = float(os.getenv("AI_INPUT_COST_PER_1M", "0") or "0")
AI_OUTPUT_COST_PER_1M = float(os.getenv("AI_OUTPUT_COST_PER_1M", "0") or "0")
