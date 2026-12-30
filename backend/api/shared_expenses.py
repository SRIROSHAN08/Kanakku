import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.database import record_event, utc_now
from backend.services.finance import EXPENSE_CATEGORIES, record_action

router = APIRouter(prefix="/api/shared-expenses", tags=["shared expenses"])


class SharedExpenseCreate(BaseModel):
    amount: float = Field(gt=0, le=100_000_000)
    member_count: int = Field(ge=2, le=100)
    category: str = Field(default="Food & drink", min_length=1, max_length=60)
    note: str = Field(default="", max_length=300)
    date: date
    include_in_active_trip: bool = True


class MemberSettlement(BaseModel):
    status: str = Field(pattern=r"^(paid|covered)$")
    date: date
    note: str = Field(default="", max_length=300)


def split_with_owner_remainder(total: float, member_count: int) -> list[float]:
    total_cents = round(total * 100)
    base_share = total_cents // member_count
    return [base_share / 100 for _ in range(member_count - 1)]


def list_shared_expenses(connection: sqlite3.Connection, user_id: int) -> list[dict]:
    groups = connection.execute(
        """
        SELECT s.*, e.id AS entry_id, e.is_voided AS entry_voided
        FROM shared_expenses s
        JOIN entries e ON e.id = s.entry_id AND e.user_id = s.user_id
        WHERE s.user_id = ? AND s.is_voided = 0 AND e.is_voided = 0
        ORDER BY s.entry_date DESC, s.id DESC
        """,
        (user_id,),
    ).fetchall()
    result = []
    for group in groups:
        members = connection.execute(
            """
            SELECT id, member_number, share_amount, status
            FROM shared_members WHERE shared_expense_id = ? ORDER BY member_number
            """,
            (group["id"],),
        ).fetchall()
        pending_total = sum(member["share_amount"] for member in members if member["status"] == "pending")
        repaid_total = sum(member["share_amount"] for member in members if member["status"] == "paid")
        expense = dict(group)
        expense.pop("entry_voided", None)
        expense.pop("is_voided", None)
        expense["date"] = expense.pop("entry_date")
        expense["outstanding"] = round(pending_total, 2)
        expense["repaid"] = round(repaid_total, 2)
        expense["collected"] = sum(member["status"] == "paid" for member in members)
        expense["covered"] = sum(member["status"] == "covered" for member in members)
        expense["members"] = [dict(member) for member in members]
        result.append(expense)
    return result


@router.get("")
def get_shared_expenses(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    return list_shared_expenses(connection, user["id"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_shared_expense(
    payload: SharedExpenseCreate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    if payload.category.strip() not in EXPENSE_CATEGORIES:
        raise HTTPException(status_code=422, detail="Choose a valid spending category")
    member_shares = split_with_owner_remainder(payload.amount, payload.member_count)
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        active_trip = connection.execute(
            "SELECT id FROM trips WHERE user_id = ? AND status = 'active' LIMIT 1",
            (user["id"],),
        ).fetchone() if payload.include_in_active_trip else None
        trip_id = active_trip["id"] if active_trip else None
        cursor = connection.execute(
            """
            INSERT INTO entries (type, amount, category, note, entry_date, user_id, trip_id)
            VALUES ('expense', ?, 'Shared expenses', ?, ?, ?, ?) RETURNING id
            """,
            (payload.amount, payload.note.strip(), payload.date.isoformat(), user["id"], trip_id),
        )
        entry_id = cursor.fetchone()["id"]
        split_cursor = connection.execute(
            """
            INSERT INTO shared_expenses (
                user_id, entry_id, total_amount, member_count, category, note, entry_date, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
            """,
            (
                user["id"], entry_id, payload.amount, payload.member_count,
                payload.category.strip(), payload.note.strip(), payload.date.isoformat(), utc_now(),
            ),
        )
        split_id = split_cursor.fetchone()["id"]
        connection.executemany(
            "INSERT INTO shared_members (shared_expense_id, member_number, share_amount) VALUES (?, ?, ?)",
            [(split_id, index + 1, share) for index, share in enumerate(member_shares)],
        )
        record_action(connection, user["id"], entry_id, "shared_expense_created")
        record_event(connection, user["id"], "shared_expense_created", {"member_count": payload.member_count})
        created_split = next(split for split in list_shared_expenses(connection, user["id"]) if split["id"] == split_id)
    return created_split


@router.post("/{split_id}/members/{member_id}/settle")
def settle_member(
    split_id: int,
    member_id: int,
    payload: MemberSettlement,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        split = connection.execute(
            """
            SELECT s.* FROM shared_expenses s JOIN entries e ON e.id = s.entry_id
            WHERE s.id = ? AND s.user_id = ? AND s.is_voided = 0 AND e.is_voided = 0
            """,
            (split_id, user["id"]),
        ).fetchone()
        if not split:
            raise HTTPException(status_code=404, detail="Shared expense not found")
        member = connection.execute(
            "SELECT * FROM shared_members WHERE id = ? AND shared_expense_id = ?",
            (member_id, split_id),
        ).fetchone()
        if not member:
            raise HTTPException(status_code=404, detail="Shared member not found")
        if member["status"] != "pending":
            raise HTTPException(status_code=409, detail="This member has already been settled")

        repayment_entry_id = None
        if payload.status == "paid":
            cursor = connection.execute(
                """
                INSERT INTO entries (
                    type, amount, category, note, entry_date, related_id, user_id
                ) VALUES ('reimbursement', ?, 'Shared expenses', ?, ?, ?, ?) RETURNING id
                """,
                (
                    member["share_amount"],
                    payload.note.strip() or f"Shared expense member {member['member_number']} paid",
                    payload.date.isoformat(),
                    split["entry_id"],
                    user["id"],
                ),
            )
            repayment_entry_id = cursor.fetchone()["id"]
        connection.execute(
            "UPDATE shared_members SET status = ?, repayment_entry_id = ? WHERE id = ?",
            (payload.status, repayment_entry_id, member_id),
        )
        record_action(
            connection,
            user["id"],
            repayment_entry_id or split["entry_id"],
            "shared_member_settled",
            target_type="shared_member",
            target_id=member_id,
            previous_state={"status": "pending", "repayment_entry_id": None},
            next_state={"status": payload.status, "repayment_entry_id": repayment_entry_id},
        )
        record_event(
            connection,
            user["id"],
            "shared_member_settled",
            {"member_number": member["member_number"], "status": payload.status},
        )
        updated_split = next(item for item in list_shared_expenses(connection, user["id"]) if item["id"] == split_id)
    return updated_split
