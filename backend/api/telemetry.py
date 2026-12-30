import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import current_user_with_csrf, get_connection
from backend.core.database import record_event

router = APIRouter(prefix="/api/events", tags=["activity"])


class ClientEvent(BaseModel):
    event_type: Literal["page_view"]
    screen: Literal["overview", "transactions", "friends", "shared", "borrowed", "trips", "analyzer", "guide", "admin"]


@router.post("", status_code=202)
def create_event(
    payload: ClientEvent,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    if payload.screen == "admin" and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    with connection:
        record_event(connection, user["id"], payload.event_type, {"screen": payload.screen})
    return {"status": "recorded"}
