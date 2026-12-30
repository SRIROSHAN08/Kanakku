import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.database import utc_now
from backend.core.release_notes import RELEASE_ANNOUNCEMENTS

router = APIRouter(prefix="/api/announcements", tags=["announcements"])
ANNOUNCEMENT_IDS = {announcement["id"] for announcement in RELEASE_ANNOUNCEMENTS}


@router.get("")
def list_announcements(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    seen = {
        row["announcement_id"]
        for row in connection.execute(
            "SELECT announcement_id FROM user_seen_announcements WHERE user_id = ?",
            (user["id"],),
        ).fetchall()
    }
    return [
        {**announcement, "seen": announcement["id"] in seen}
        for announcement in RELEASE_ANNOUNCEMENTS
    ]


@router.post("/{announcement_id}/seen")
def mark_announcement_seen(
    announcement_id: str,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    if announcement_id not in ANNOUNCEMENT_IDS:
        raise HTTPException(status_code=404, detail="Announcement not found")
    with connection:
        connection.execute(
            """
            INSERT INTO user_seen_announcements (user_id, announcement_id, seen_at)
            VALUES (?, ?, ?)
            ON CONFLICT (user_id, announcement_id) DO NOTHING
            """,
            (user["id"], announcement_id, utc_now()),
        )
    return {"status": "seen", "announcement_id": announcement_id}
