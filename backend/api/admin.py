import json
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from backend.api.dependencies import get_connection, require_admin

router = APIRouter(prefix="/api/admin", tags=["administration"])


@router.get("/overview")
def admin_overview(
    _: dict = Depends(require_admin),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=30)).isoformat()
    users = connection.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END) AS new_30d,
               SUM(CASE WHEN id IN (
                   SELECT DISTINCT user_id FROM audit_events
                   WHERE event_type = 'login' AND created_at >= ?
               ) THEN 1 ELSE 0 END) AS active_30d
        FROM users WHERE role = 'user'
        """,
        (since, since),
    ).fetchone()
    transactions = connection.execute(
        "SELECT COUNT(*) AS total, COUNT(DISTINCT user_id) AS users FROM entries WHERE is_voided = 0",
    ).fetchone()
    ai = connection.execute(
        """
        SELECT COUNT(*) AS requests, COALESCE(SUM(input_tokens), 0) AS input_tokens,
               COALESCE(SUM(output_tokens), 0) AS output_tokens,
               COALESCE(SUM(cost_usd), 0) AS cost_usd
        FROM ai_usage
        """,
    ).fetchone()
    recent_events = connection.execute(
        """
        SELECT a.id, a.user_id, a.event_type, a.metadata_json, a.created_at, u.email
        FROM audit_events a LEFT JOIN users u ON u.id = a.user_id
        ORDER BY a.id DESC LIMIT 10
        """
    ).fetchall()
    daily_usage = connection.execute(
        """
        SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS requests,
               COALESCE(SUM(cost_usd), 0) AS cost_usd
        FROM ai_usage WHERE created_at >= ?
        GROUP BY substr(created_at, 1, 10) ORDER BY day
        """,
        (since,),
    ).fetchall()
    return {
        "users": {
            "total": users["total"] or 0,
            "new_30d": users["new_30d"] or 0,
            "active_30d": users["active_30d"] or 0,
        },
        "transactions": {
            "total": transactions["total"] or 0,
            "users": transactions["users"] or 0,
        },
        "ai": {
            "requests": ai["requests"] or 0,
            "input_tokens": ai["input_tokens"] or 0,
            "output_tokens": ai["output_tokens"] or 0,
            "cost_usd": round(ai["cost_usd"] or 0, 6),
        },
        "ai_daily": [dict(row) for row in daily_usage],
        "recent_events": [
            {
                "id": row["id"],
                "event_type": row["event_type"],
                "metadata": json.loads(row["metadata_json"]),
                "created_at": row["created_at"],
                "email": row["email"] or ("Unauthenticated" if row["user_id"] is None else "Deleted account"),
            }
            for row in recent_events
        ],
    }


@router.get("/users")
def admin_users(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: dict = Depends(require_admin),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    total = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    rows = connection.execute(
        """
        SELECT u.id, u.email, u.role, u.is_active, u.created_at,
               (SELECT COUNT(*) FROM entries e WHERE e.user_id = u.id AND e.is_voided = 0) AS transactions,
               (SELECT COUNT(*) FROM ai_usage a WHERE a.user_id = u.id) AS ai_requests
        FROM users u ORDER BY u.id LIMIT ? OFFSET ?
        """,
        (limit, offset),
    ).fetchall()
    return {"total": total, "items": [dict(row) for row in rows]}
