import json
import sqlite3
from datetime import datetime

from fastapi import HTTPException

from backend.core.database import record_event, utc_now

EXPENSE_CATEGORIES = frozenset({
    "Food & drink", "Transport", "Fuel", "Shopping", "Home", "Utilities", "Bills",
    "Health", "Gym", "Education", "Personal care", "Subscriptions", "Entertainment",
    "Travel", "Gifts & donations", "Other",
})
ALLOWED_CATEGORIES = EXPENSE_CATEGORIES | {
    "Borrowed money", "Loan repayment", "Other income", "Shared expenses", "Friends paid", "Salary & income",
}


def month_bounds(month: str) -> tuple[str, str]:
    try:
        parsed = datetime.strptime(month, "%Y-%m")
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Month must use YYYY-MM format") from error
    if parsed.strftime("%Y-%m") != month:
        raise HTTPException(status_code=422, detail="Month must use YYYY-MM format")
    start = parsed.strftime("%Y-%m-01")
    end = f"{parsed.year + (parsed.month == 12):04d}-{1 if parsed.month == 12 else parsed.month + 1:02d}-01"
    return start, end


def serialize_entry(row: sqlite3.Row, paid: float = 0) -> dict:
    entry = dict(row)
    entry["date"] = entry.pop("entry_date")
    entry["repaid"] = round(paid, 2)
    entry["outstanding"] = round(max(entry["amount"] - paid, 0), 2)
    entry.pop("is_voided", None)
    return entry


def loan_balances(connection: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = connection.execute(
        """
        SELECT e.*, COALESCE(SUM(r.amount), 0) AS repaid
        FROM entries e
        LEFT JOIN entries r
            ON r.related_id = e.id AND r.type = 'reimbursement'
            AND r.user_id = e.user_id AND r.is_voided = 0
        WHERE e.user_id = ? AND e.is_voided = 0
            AND e.type = 'expense' AND e.category = 'Friends paid'
        GROUP BY e.id
        ORDER BY e.entry_date DESC, e.id DESC
        """,
        (user_id,),
    ).fetchall()
    return [serialize_entry(row, row["repaid"]) for row in rows]


def borrowed_balances(connection: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = connection.execute(
        """
        SELECT e.*, COALESCE(SUM(r.amount), 0) AS repaid
        FROM entries e
        LEFT JOIN entries r
            ON r.related_id = e.id AND r.type = 'expense'
            AND r.category = 'Loan repayment'
            AND r.user_id = e.user_id AND r.is_voided = 0
        WHERE e.user_id = ? AND e.is_voided = 0
            AND e.type = 'income' AND e.category = 'Borrowed money'
        GROUP BY e.id
        ORDER BY e.entry_date DESC, e.id DESC
        """,
        (user_id,),
    ).fetchall()
    return [serialize_entry(row, row["repaid"]) for row in rows]


def record_action(
    connection: sqlite3.Connection,
    user_id: int,
    entry_id: int,
    action_type: str,
    *,
    target_type: str = "entry",
    target_id: int | None = None,
    previous_state: dict | None = None,
    next_state: dict | None = None,
) -> None:
    connection.execute(
        "DELETE FROM action_history WHERE user_id = ? AND is_undone = 1",
        (user_id,),
    )
    connection.execute(
        """
        INSERT INTO action_history (
            user_id, entry_id, action_type, created_at, target_type, target_id,
            previous_json, next_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            entry_id,
            action_type,
            utc_now(),
            target_type,
            target_id if target_id is not None else entry_id,
            json.dumps(previous_state) if previous_state is not None else None,
            json.dumps(next_state) if next_state is not None else None,
        ),
    )
    record_event(connection, user_id, action_type)
