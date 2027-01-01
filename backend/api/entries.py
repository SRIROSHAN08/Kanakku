import sqlite3
from datetime import date as DateType
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.database import record_event
from backend.services.finance import (
    ALLOWED_CATEGORIES, borrowed_balances, loan_balances, month_bounds, record_action, serialize_entry,
)

router = APIRouter(prefix="/api", tags=["finances"])


class EntryCreate(BaseModel):
    type: Literal["income", "expense"]
    amount: float = Field(gt=0, le=100_000_000)
    category: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=300)
    date: DateType
    friend_name: str | None = Field(default=None, max_length=80)
    include_in_active_trip: bool = True

    @field_validator("category")
    @classmethod
    def clean_category(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Category cannot be blank")
        return cleaned

    @field_validator("friend_name")
    @classmethod
    def clean_friend_name(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class RepaymentCreate(BaseModel):
    amount: float = Field(gt=0, le=100_000_000)
    date: DateType
    note: str = Field(default="", max_length=300)


class BorrowingCreate(BaseModel):
    amount: float = Field(gt=0, le=100_000_000)
    lender_name: str = Field(min_length=1, max_length=80)
    date: DateType
    note: str = Field(default="", max_length=300)

    @field_validator("lender_name")
    @classmethod
    def clean_lender_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Lender name cannot be blank")
        return cleaned


class EntryUpdate(BaseModel):
    amount: float | None = Field(default=None, gt=0, le=100_000_000)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    note: str | None = Field(default=None, max_length=300)
    date: DateType | None = None
    member_count: int | None = Field(default=None, ge=2, le=100)


def entry_payload(connection: sqlite3.Connection, row: sqlite3.Row, paid: float = 0) -> dict:
    entry = serialize_entry(row, paid)
    split = connection.execute(
        "SELECT id, member_count, category FROM shared_expenses WHERE entry_id = ? AND is_voided = 0",
        (row["id"],),
    ).fetchone()
    entry["is_shared_expense"] = split is not None
    entry["shared_expense_id"] = split["id"] if split else None
    entry["member_count"] = split["member_count"] if split else None
    if split:
        entry["category"] = split["category"]
    return entry


@router.get("/dashboard")
def dashboard(
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    today = DateType.today()
    start, end = month_bounds(month)
    rows = connection.execute(
        """
        SELECT * FROM entries
        WHERE user_id = ? AND is_voided = 0 AND entry_date >= ? AND entry_date < ?
        ORDER BY entry_date DESC, id DESC
        """,
        (user["id"], start, end),
    ).fetchall()
    income = sum(row["amount"] for row in rows if row["type"] == "income")
    borrowed = sum(
        row["amount"] for row in rows
        if row["type"] == "income" and row["category"] == "Borrowed money"
    )
    income -= borrowed
    gross_expenses = sum(row["amount"] for row in rows if row["type"] == "expense")
    reimbursements = sum(row["amount"] for row in rows if row["type"] == "reimbursement")
    salary_cycle = None
    if month == today.strftime("%Y-%m"):
        latest_salary = connection.execute(
            """
            SELECT entry_date FROM entries
            WHERE user_id = ? AND is_voided = 0 AND type = 'income'
                AND category = 'Salary & income' AND entry_date <= ?
            ORDER BY entry_date DESC, id DESC LIMIT 1
            """,
            (user["id"], today.isoformat()),
        ).fetchone()
        if latest_salary:
            salary_date = latest_salary["entry_date"]
            cycle_rows = connection.execute(
                """
                SELECT type, category, amount FROM entries
                WHERE user_id = ? AND is_voided = 0
                    AND entry_date >= ? AND entry_date <= ?
                """,
                (user["id"], salary_date, today.isoformat()),
            ).fetchall()
            cycle_income = sum(
                row["amount"] for row in cycle_rows
                if row["type"] == "income" and row["category"] != "Borrowed money"
            )
            cycle_borrowed = sum(
                row["amount"] for row in cycle_rows
                if row["type"] == "income" and row["category"] == "Borrowed money"
            )
            cycle_gross_expenses = sum(row["amount"] for row in cycle_rows if row["type"] == "expense")
            cycle_reimbursements = sum(
                row["amount"] for row in cycle_rows if row["type"] == "reimbursement"
            )
            salary_cycle = {
                "salary_date": salary_date,
                "income": round(cycle_income, 2),
                "gross_expenses": round(cycle_gross_expenses, 2),
                "expenses": round(max(0, cycle_gross_expenses - cycle_reimbursements), 2),
                "reimbursements": round(cycle_reimbursements, 2),
                "borrowed": round(cycle_borrowed, 2),
                "remaining": round(
                    cycle_income - cycle_gross_expenses + cycle_reimbursements + cycle_borrowed,
                    2,
                ),
            }
    categories: dict[str, float] = {}
    daily: dict[str, float] = {}
    expense_categories = {
        row["id"]: row["split_category"] or row["category"]
        for row in connection.execute(
            """
            SELECT e.id, e.category, s.category AS split_category
            FROM entries e LEFT JOIN shared_expenses s
                ON s.entry_id = e.id AND s.user_id = e.user_id AND s.is_voided = 0
            WHERE e.user_id = ? AND e.type = 'expense' AND e.is_voided = 0
            """,
            (user["id"],),
        ).fetchall()
    }
    for row in rows:
        if row["type"] == "expense":
            category = expense_categories.get(row["id"], row["category"])
            categories[category] = categories.get(category, 0) + row["amount"]
            daily[row["entry_date"][8:10]] = daily.get(row["entry_date"][8:10], 0) + row["amount"]
        elif row["type"] == "reimbursement":
            category = expense_categories.get(row["related_id"], "Friends paid")
            categories[category] = categories.get(category, 0) - row["amount"]

    loans = loan_balances(connection, user["id"])
    borrowings = borrowed_balances(connection, user["id"])
    loan_by_id = {loan["id"]: loan for loan in loans}
    recent = [entry_payload(connection, row, loan_by_id.get(row["id"], {}).get("repaid", 0)) for row in rows[:8]]
    from backend.api.shared_expenses import list_shared_expenses

    splits = list_shared_expenses(connection, user["id"])
    split_outstanding = sum(split["outstanding"] for split in splits)
    split_open = sum(split["outstanding"] > 0 for split in splits)
    return {
        "month": month,
        "salary_cycle": salary_cycle,
        "income": round(income, 2),
        "gross_expenses": round(gross_expenses, 2),
        "reimbursements": round(reimbursements, 2),
        "expenses": round(max(0, gross_expenses - reimbursements), 2),
        "remaining": round(income - gross_expenses + reimbursements + borrowed, 2),
        "borrowed": round(borrowed, 2),
        "loan_repayments": round(sum(
            row["amount"] for row in rows
            if row["type"] == "expense" and row["category"] == "Loan repayment"
        ), 2),
        "borrowed_outstanding": round(sum(loan["outstanding"] for loan in borrowings), 2),
        "friends_owe": round(sum(loan["outstanding"] for loan in loans) + split_outstanding, 2),
        "open_loans": sum(loan["outstanding"] > 0 for loan in loans) + split_open,
        "categories": [
            {"category": category, "amount": round(amount, 2)}
            for category, amount in sorted(categories.items(), key=lambda item: item[1], reverse=True)
            if amount > 0
        ],
        "daily": [{"day": day, "amount": round(amount, 2)} for day, amount in sorted(daily.items())],
        "recent": recent,
    }


@router.get("/entries")
def list_entries(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    if month:
        start, end = month_bounds(month)
        rows = connection.execute(
            """
            SELECT * FROM entries WHERE user_id = ? AND is_voided = 0
                AND entry_date >= ? AND entry_date < ? ORDER BY entry_date DESC, id DESC
            """,
            (user["id"], start, end),
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT * FROM entries WHERE user_id = ? AND is_voided = 0 ORDER BY entry_date DESC, id DESC",
            (user["id"],),
        ).fetchall()
    loans = {loan["id"]: loan for loan in loan_balances(connection, user["id"])}
    return [entry_payload(connection, row, loans.get(row["id"], {}).get("repaid", 0)) for row in rows]


@router.get("/friends")
def friends(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    return [loan for loan in loan_balances(connection, user["id"]) if loan["outstanding"] > 0]


@router.get("/borrowings")
def list_borrowings(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    return borrowed_balances(connection, user["id"])


@router.post("/borrowings", status_code=status.HTTP_201_CREATED)
def create_borrowing(
    payload: BorrowingCreate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO entries (type, amount, category, note, entry_date, friend_name, user_id)
            VALUES ('income', ?, 'Borrowed money', ?, ?, ?, ?) RETURNING id
            """,
            (
                payload.amount, payload.note.strip(), payload.date.isoformat(),
                payload.lender_name, user["id"],
            ),
        )
        entry_id = cursor.fetchone()["id"]
        record_action(connection, user["id"], entry_id, "borrowing_created")
        row = connection.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    return serialize_entry(row)


@router.post("/borrowings/{entry_id}/repayments", status_code=status.HTTP_201_CREATED)
def repay_borrowing(
    entry_id: int,
    payload: RepaymentCreate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        borrowing = connection.execute(
            """
            SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 0
                AND type = 'income' AND category = 'Borrowed money'
            """,
            (entry_id, user["id"]),
        ).fetchone()
        if not borrowing:
            raise HTTPException(status_code=404, detail="Borrowed money record not found")
        repaid = connection.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM entries
            WHERE related_id = ? AND user_id = ? AND type = 'expense'
                AND category = 'Loan repayment' AND is_voided = 0
            """,
            (entry_id, user["id"]),
        ).fetchone()[0]
        outstanding = round(borrowing["amount"] - repaid, 2)
        if payload.amount > outstanding + 0.001:
            raise HTTPException(
                status_code=422,
                detail=f"Repayment exceeds the outstanding balance of {outstanding:.2f}",
            )
        cursor = connection.execute(
            """
            INSERT INTO entries (type, amount, category, note, entry_date, friend_name, related_id, user_id)
            VALUES ('expense', ?, 'Loan repayment', ?, ?, ?, ?, ?) RETURNING id
            """,
            (
                payload.amount,
                payload.note.strip() or f"Repayment to {borrowing['friend_name']}",
                payload.date.isoformat(),
                borrowing["friend_name"],
                entry_id,
                user["id"],
            ),
        )
        repayment_id = cursor.fetchone()["id"]
        record_action(connection, user["id"], repayment_id, "loan_repayment_recorded")
        repayment = connection.execute("SELECT * FROM entries WHERE id = ?", (repayment_id,)).fetchone()
    return serialize_entry(repayment)


@router.get("/legacy-shared-expenses")
def legacy_shared_expenses(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> list[dict]:
    return [
        loan for loan in loan_balances(connection, user["id"])
        if loan["category"] == "Friends paid"
    ]


@router.post("/entries", status_code=status.HTTP_201_CREATED)
def create_entry(
    payload: EntryCreate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    if payload.category in {"Borrowed money", "Loan repayment"}:
        raise HTTPException(status_code=422, detail="Use the Borrowed money section to record a loan")
    if payload.category not in ALLOWED_CATEGORIES or payload.category == "Shared expenses":
        raise HTTPException(status_code=422, detail="Choose a valid transaction category")
    if payload.category == "Friends paid" and payload.type != "expense":
        raise HTTPException(status_code=422, detail="Friends paid must be recorded as an expense")
    if payload.category == "Salary & income" and payload.type != "income":
        raise HTTPException(status_code=422, detail="Salary & income must be recorded as income")
    if payload.category == "Other income" and payload.type != "income":
        raise HTTPException(status_code=422, detail="Other income must be recorded as income")
    if payload.category == "Friends paid" and not payload.friend_name:
        raise HTTPException(status_code=422, detail="Add the friend's name for this expense")
    if payload.category != "Friends paid" and payload.friend_name:
        raise HTTPException(status_code=422, detail="Friend name is only used for Friends paid expenses")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        active_trip = connection.execute(
            "SELECT id FROM trips WHERE user_id = ? AND status = 'active' LIMIT 1",
            (user["id"],),
        ).fetchone() if payload.type == "expense" and payload.include_in_active_trip else None
        trip_id = active_trip["id"] if active_trip else None
        cursor = connection.execute(
            """
            INSERT INTO entries (type, amount, category, note, entry_date, friend_name, user_id, trip_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
            """,
            (
                payload.type, payload.amount, payload.category, payload.note.strip(),
                payload.date.isoformat(), payload.friend_name, user["id"], trip_id,
            ),
        )
        entry_id = cursor.fetchone()["id"]
        record_action(connection, user["id"], entry_id, "entry_created")
        row = connection.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        created_entry = entry_payload(connection, row)
    return created_entry


@router.put("/entries/{entry_id}")
def update_entry(
    entry_id: int,
    payload: EntryUpdate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide at least one field to update")
    if "category" in changes:
        changes["category"] = changes["category"].strip()
        if changes["category"] not in ALLOWED_CATEGORIES:
            raise HTTPException(status_code=422, detail="Choose a valid transaction category")
        if changes["category"] in {
            "Borrowed money", "Loan repayment", "Other income", "Shared expenses", "Friends paid", "Salary & income",
        }:
            raise HTTPException(status_code=422, detail="Choose a regular expense category")
    if "note" in changes:
        changes["note"] = changes["note"].strip()
    if "date" in changes:
        changes["date"] = changes["date"].isoformat()

    with connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 0 AND type = 'expense'",
            (entry_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Expense not found")
        if row["category"] == "Loan repayment":
            raise HTTPException(status_code=409, detail="Undo this loan repayment to correct it")
        split = connection.execute(
            "SELECT * FROM shared_expenses WHERE entry_id = ? AND user_id = ? AND is_voided = 0",
            (entry_id, user["id"]),
        ).fetchone()
        dependents = connection.execute(
            """
            SELECT 1 FROM entries WHERE related_id = ? AND user_id = ?
                AND type = 'reimbursement' AND is_voided = 0 LIMIT 1
            """,
            (entry_id, user["id"]),
        ).fetchone()
        if split:
            if any(member["status"] != "pending" for member in connection.execute(
                "SELECT status FROM shared_members WHERE shared_expense_id = ?", (split["id"],)
            ).fetchall()):
                raise HTTPException(status_code=409, detail="Undo member payments before editing this shared expense")
            if dependents:
                raise HTTPException(status_code=409, detail="Undo repayments before editing this shared expense")
        elif dependents:
            raise HTTPException(status_code=409, detail="Undo repayments before editing this expense")
        if "member_count" in changes and not split:
            raise HTTPException(status_code=422, detail="Member count only applies to shared expenses")
        previous = {
            "amount": row["amount"],
            "note": row["note"],
            "date": row["entry_date"],
            "category": split["category"] if split else row["category"],
            "member_count": split["member_count"] if split else None,
        }
        amount = changes.get("amount", row["amount"])
        note = changes.get("note", row["note"])
        date_value = changes.get("date", row["entry_date"])
        category = changes.get("category", previous["category"])
        member_count = changes.get("member_count", previous["member_count"])
        next_state = {
            "amount": amount,
            "note": note,
            "date": date_value,
            "category": category,
            "member_count": member_count,
        }
        connection.execute(
            "UPDATE entries SET amount = ?, note = ?, entry_date = ? WHERE id = ? AND user_id = ?",
            (amount, note, date_value, entry_id, user["id"]),
        )
        if split:
            connection.execute(
                """
                UPDATE shared_expenses SET total_amount = ?, category = ?, note = ?, entry_date = ?,
                    member_count = ? WHERE id = ? AND user_id = ?
                """,
                (amount, category, note, date_value, member_count, split["id"], user["id"]),
            )
            member_rows = connection.execute(
                "SELECT id FROM shared_members WHERE shared_expense_id = ? ORDER BY member_number",
                (split["id"],),
            ).fetchall()
            shares = [round(round(amount * 100) // member_count / 100, 2) for _ in range(member_count - 1)]
            current_ids = [member["id"] for member in member_rows]
            for index, share in enumerate(shares):
                if index < len(current_ids):
                    connection.execute(
                        "UPDATE shared_members SET member_number = ?, share_amount = ? WHERE id = ?",
                        (index + 1, share, current_ids[index]),
                    )
                else:
                    connection.execute(
                        """
                        INSERT INTO shared_members (shared_expense_id, member_number, share_amount)
                        VALUES (?, ?, ?)
                        """,
                        (split["id"], index + 1, share),
                    )
            for member_id in current_ids[len(shares):]:
                connection.execute("DELETE FROM shared_members WHERE id = ?", (member_id,))
        else:
            category = category or row["category"]
            connection.execute(
                "UPDATE entries SET category = ? WHERE id = ? AND user_id = ?",
                (category, entry_id, user["id"]),
            )
        record_action(
            connection, user["id"], entry_id, "entry_updated",
            previous_state=previous, next_state=next_state,
        )
        record_event(connection, user["id"], "expense_updated")
        updated = connection.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        updated_payload = entry_payload(connection, updated)
    return updated_payload


@router.delete("/entries/{entry_id}")
def delete_entry(
    entry_id: int,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 0 AND type = 'expense'",
            (entry_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Expense not found")
        if row["category"] == "Loan repayment":
            raise HTTPException(status_code=409, detail="Undo this loan repayment instead of deleting it")
        split = connection.execute(
            "SELECT id FROM shared_expenses WHERE entry_id = ? AND user_id = ? AND is_voided = 0",
            (entry_id, user["id"]),
        ).fetchone()
        dependents = connection.execute(
            """
            SELECT 1 FROM entries WHERE related_id = ? AND user_id = ?
                AND type = 'reimbursement' AND is_voided = 0 LIMIT 1
            """,
            (entry_id, user["id"]),
        ).fetchone()
        settled_members = connection.execute(
            "SELECT 1 FROM shared_members WHERE shared_expense_id = ? AND status != 'pending' LIMIT 1",
            (split["id"],),
        ).fetchone() if split else None
        if dependents or settled_members:
            raise HTTPException(
                status_code=409,
                detail="Undo linked repayments and member settlements before deleting this expense",
            )
        connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?", (entry_id, user["id"]))
        if split:
            connection.execute("UPDATE shared_expenses SET is_voided = 1 WHERE id = ?", (split["id"],))
        record_action(connection, user["id"], entry_id, "entry_deleted")
        record_event(connection, user["id"], "expense_deleted")
    return {"status": "deleted"}


@router.post("/entries/{entry_id}/repayments", status_code=status.HTTP_201_CREATED)
def add_repayment(
    entry_id: int,
    payload: RepaymentCreate,
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        loan = connection.execute(
            """
            SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 0
                AND type = 'expense' AND category = 'Friends paid'
            """,
            (entry_id, user["id"]),
        ).fetchone()
        if not loan:
            raise HTTPException(status_code=404, detail="Friends paid expense not found")
        repaid = connection.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM entries
            WHERE related_id = ? AND user_id = ? AND type = 'reimbursement' AND is_voided = 0
            """,
            (entry_id, user["id"]),
        ).fetchone()[0]
        outstanding = round(loan["amount"] - repaid, 2)
        if payload.amount > outstanding + 0.001:
            raise HTTPException(status_code=422, detail=f"Repayment exceeds the outstanding balance of {outstanding:.2f}")
        cursor = connection.execute(
            """
            INSERT INTO entries (type, amount, category, note, entry_date, friend_name, related_id, user_id)
            VALUES ('reimbursement', ?, 'Friends paid', ?, ?, ?, ?, ?) RETURNING id
            """,
            (
                payload.amount, payload.note.strip() or f"Repayment from {loan['friend_name']}",
                payload.date.isoformat(), loan["friend_name"], entry_id, user["id"],
            ),
        )
        repayment_id = cursor.fetchone()["id"]
        record_action(connection, user["id"], repayment_id, "repayment_recorded")
        row = connection.execute("SELECT * FROM entries WHERE id = ?", (repayment_id,)).fetchone()
    return serialize_entry(row)
