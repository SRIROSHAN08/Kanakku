import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.database import record_event, utc_now

router = APIRouter(prefix="/api/trips", tags=["trips"])


class TripCreate(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    budget: float | None = Field(default=None, gt=0, le=100_000_000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Trip title cannot be blank")
        return title


class TripUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    budget: float | None = Field(default=None, gt=0, le=100_000_000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        title = value.strip()
        if not title:
            raise ValueError("Trip title cannot be blank")
        return title


def trip_payload(connection: sqlite3.Connection, trip: sqlite3.Row, user_id: int) -> dict:
    expenses = connection.execute(
        """
        SELECT e.id, e.amount, COALESCE(s.category, e.category) AS category,
            e.note, e.entry_date,
            COALESCE((
                SELECT SUM(r.amount) FROM entries r
                WHERE r.related_id = e.id AND r.user_id = e.user_id
                    AND r.type = 'reimbursement' AND r.is_voided = 0
            ), 0) AS reimbursed
        FROM entries e
        LEFT JOIN shared_expenses s
            ON s.entry_id = e.id AND s.user_id = e.user_id AND s.is_voided = 0
        WHERE e.user_id = ? AND e.trip_id = ? AND e.type = 'expense' AND e.is_voided = 0
        ORDER BY e.entry_date DESC, e.id DESC
        """,
        (user_id, trip["id"]),
    ).fetchall()
    gross_spent = sum(expense["amount"] for expense in expenses)
    reimbursed = sum(expense["reimbursed"] for expense in expenses)
    categories: dict[str, float] = {}
    items = []
    for expense in expenses:
        net_amount = max(0, expense["amount"] - expense["reimbursed"])
        categories[expense["category"]] = categories.get(expense["category"], 0) + net_amount
        items.append({
            "id": expense["id"],
            "amount": round(expense["amount"], 2),
            "reimbursed": round(expense["reimbursed"], 2),
            "net_amount": round(net_amount, 2),
            "category": expense["category"],
            "note": expense["note"],
            "date": expense["entry_date"],
        })
    result = dict(trip)
    result.update({
        "gross_spent": round(gross_spent, 2),
        "reimbursements": round(reimbursed, 2),
        "net_spent": round(max(0, gross_spent - reimbursed), 2),
        "budget_remaining": (
            round(max(0, trip["budget"] - max(0, gross_spent - reimbursed)), 2)
            if trip["budget"] is not None else None
        ),
        "categories": [
            {"category": category, "amount": round(amount, 2)}
            for category, amount in sorted(categories.items(), key=lambda item: item[1], reverse=True)
            if amount > 0
        ],
        "expenses": items,
    })
    return result


def get_trip(connection: sqlite3.Connection, user_id: int, trip_id: int) -> sqlite3.Row:
    trip = connection.execute(
        "SELECT * FROM trips WHERE id = ? AND user_id = ?",
        (trip_id, user_id),
    ).fetchone()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


@router.get("")
def list_trips(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    trips = connection.execute(
        """
        SELECT * FROM trips WHERE user_id = ?
        ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END, updated_at DESC, id DESC
        """,
        (user["id"],),
    ).fetchall()
    return [trip_payload(connection, trip, user["id"]) for trip in trips]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_trip(
    payload: TripCreate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        active = connection.execute(
            "SELECT 1 FROM trips WHERE user_id = ? AND status = 'active' LIMIT 1",
            (user["id"],),
        ).fetchone()
        if active:
            raise HTTPException(status_code=409, detail="Finish or reopen your current trip before starting another")
        now = utc_now()
        try:
            cursor = connection.execute(
                """
                INSERT INTO trips (user_id, title, budget, status, created_at, updated_at)
                VALUES (?, ?, ?, 'active', ?, ?) RETURNING id
                """,
                (user["id"], payload.title, payload.budget, now, now),
            )
        except sqlite3.IntegrityError as error:
            raise HTTPException(status_code=409, detail="A trip is already active") from error
        trip = get_trip(connection, user["id"], cursor.fetchone()["id"])
        record_event(connection, user["id"], "trip_started")
        result = trip_payload(connection, trip, user["id"])
    return result


@router.post("/{trip_id}/edit")
def update_trip(
    trip_id: int,
    payload: TripUpdate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide a title or budget to update")
    with connection:
        trip = get_trip(connection, user["id"], trip_id)
        title = changes.get("title", trip["title"])
        budget = changes.get("budget", trip["budget"])
        connection.execute(
            "UPDATE trips SET title = ?, budget = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (title, budget, utc_now(), trip_id, user["id"]),
        )
        record_event(connection, user["id"], "trip_updated")
        updated = get_trip(connection, user["id"], trip_id)
        result = trip_payload(connection, updated, user["id"])
    return result


@router.post("/{trip_id}/complete")
def complete_trip(
    trip_id: int,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        trip = get_trip(connection, user["id"], trip_id)
        if trip["status"] != "active":
            raise HTTPException(status_code=409, detail="This trip is already completed")
        now = utc_now()
        connection.execute(
            """
            UPDATE trips SET status = 'completed', updated_at = ?, completed_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (now, now, trip_id, user["id"]),
        )
        record_event(connection, user["id"], "trip_completed")
        result = trip_payload(connection, get_trip(connection, user["id"], trip_id), user["id"])
    return result


@router.post("/{trip_id}/reopen")
def reopen_trip(
    trip_id: int,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        trip = get_trip(connection, user["id"], trip_id)
        if trip["status"] != "completed":
            raise HTTPException(status_code=409, detail="This trip is already active")
        active = connection.execute(
            "SELECT 1 FROM trips WHERE user_id = ? AND status = 'active' LIMIT 1",
            (user["id"],),
        ).fetchone()
        if active:
            raise HTTPException(status_code=409, detail="Finish your current trip before reopening another")
        try:
            connection.execute(
                """
                UPDATE trips SET status = 'active', updated_at = ?, completed_at = NULL
                WHERE id = ? AND user_id = ?
                """,
                (utc_now(), trip_id, user["id"]),
            )
        except sqlite3.IntegrityError as error:
            raise HTTPException(status_code=409, detail="Another trip is already active") from error
        record_event(connection, user["id"], "trip_reopened")
        result = trip_payload(connection, get_trip(connection, user["id"], trip_id), user["id"])
    return result
